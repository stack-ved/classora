"""Assignment management endpoints (create, list, retrieve, update availability)."""

import logging
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from pydantic import ValidationError

from app.api.dependencies import (
    ActorContext,
    ActorRole,
    get_app_settings,
    get_current_actor,
    get_db_manager,
    get_document_storage,
    get_email_delivery_service,
    get_ocr_provider,
    get_question_classifier,
    get_whatsapp_delivery_service,
    require_teacher,
)
from app.core.config import Settings
from app.document_processing import (
    DocumentFormat,
    DocumentQuestionClassifier,
    PDFQuestionExtractionStatus,
    extract_questions_from_pdf,
)
from app.domain import Assignment, AssignmentQuestion, AssignmentStatus
from app.integrations.email_delivery import EmailDeliveryProvider
from app.integrations.ocr import OCRProvider
from app.integrations.whatsapp_delivery import WhatsAppDeliveryProvider
from app.persistence import (
    AssignmentRepository,
    ClassroomRepository,
    DatabaseManager,
    LocalDocumentStorage,
    SubmissionRepository,
)
from app.persistence.assignment_reminder_service import AssignmentReminderService
from app.persistence.guardian_notification_service import GuardianNotificationService
from app.schemas.assignment_api import (
    AssignmentCreateRequest,
    AssignmentListResponse,
    AssignmentPDFExtractionResponse,
    AssignmentResponse,
    AssignmentStatusUpdateRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/assignments", tags=["Assignments"])


@router.post(
    "/extract-from-pdf",
    response_model=AssignmentPDFExtractionResponse,
    summary="Extract Candidate Questions from Assignment PDF",
)
async def extract_assignment_questions_from_pdf(
    file: UploadFile = File(...),
    _teacher: ActorContext = Depends(require_teacher),
    storage: LocalDocumentStorage = Depends(get_document_storage),
    ocr_provider: OCRProvider | None = Depends(get_ocr_provider),
    question_classifier: DocumentQuestionClassifier | None = Depends(
        get_question_classifier
    ),
    app_settings: Settings = Depends(get_app_settings),
) -> AssignmentPDFExtractionResponse:
    """Validate an uploaded PDF, preserve the original file, and extract candidate questions.

    Never creates or publishes an assignment automatically; teacher review and confirmation
    are mandatory before saving via `POST /api/v1/assignments`.
    """
    raw_bytes = await file.read()
    safe_name = Path(file.filename or "assignment.pdf").name.strip() or "assignment.pdf"

    extraction = extract_questions_from_pdf(
        raw_bytes,
        filename=safe_name[:255],
        content_type=file.content_type,
        ocr_provider=ocr_provider,
        question_classifier=question_classifier,
        max_file_size_bytes=app_settings.MAX_UPLOAD_FILE_SIZE_BYTES,
        max_pdf_pages=app_settings.MAX_PDF_PAGES,
        render_dpi=app_settings.PDF_RENDER_DPI,
    )
    if extraction.status == PDFQuestionExtractionStatus.INVALID_DOCUMENT:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=extraction.message,
        )

    from app.document_processing import validate_document as _validate_doc

    val = _validate_doc(
        raw_bytes,
        filename=safe_name[:255],
        content_type=file.content_type,
        max_file_size_bytes=app_settings.MAX_UPLOAD_FILE_SIZE_BYTES,
        max_pdf_pages=app_settings.MAX_PDF_PAGES,
    )
    stored_format = val.detected_format or DocumentFormat.PDF
    storage_key = storage.store(raw_bytes, stored_format)
    return AssignmentPDFExtractionResponse(
        status=extraction.status,
        filename=extraction.filename,
        file_size_bytes=extraction.file_size_bytes,
        page_count=extraction.page_count,
        source_document_ref=storage_key,
        questions=extraction.questions,
        classified_blocks=extraction.classified_blocks,
        document_context=extraction.document_context,
        classifier_used=extraction.classifier_used,
        warnings=extraction.warnings,
        used_ocr_pages=extraction.used_ocr_pages,
        manual_fallback_required=extraction.manual_fallback_required,
        message=extraction.message,
    )


@router.post(
    "",
    response_model=AssignmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Assignment",
)
def create_assignment(
    payload: AssignmentCreateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
    storage: LocalDocumentStorage = Depends(get_document_storage),
    email_service: EmailDeliveryProvider = Depends(get_email_delivery_service),
    whatsapp_service: WhatsAppDeliveryProvider = Depends(get_whatsapp_delivery_service),
    app_settings: Settings = Depends(get_app_settings),
) -> AssignmentResponse:
    """Create a validated teacher assignment (requires explicit confirmation for PDF-derived questions)."""
    source_ref = payload.source_document_ref
    if source_ref is not None:
        if not payload.teacher_confirmed_extraction:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Teacher must explicitly confirm extracted PDF questions before creating the assignment.",
            )
        if not storage.exists(source_ref):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid or missing source assignment PDF reference.",
            )

    # Validate mandatory classroom ownership
    cls_repo = ClassroomRepository(db)
    classroom = cls_repo.get_by_id(payload.classroom_id)
    if classroom is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected classroom was not found. Create or select a valid class first.",
        )
    if classroom.teacher_id != teacher.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owning teacher may create assignments in this classroom.",
        )

    assignment_id = payload.assignment_id or f"assign_{uuid4().hex[:12]}"
    now = datetime.now(timezone.utc)

    # Normalize scheduled publication date
    effective_published_at: datetime | None = None
    if payload.status == AssignmentStatus.OPEN:
        if payload.published_at is not None:
            if payload.published_at.tzinfo is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Publication date must be a valid timezone-aware timestamp.",
                )
            effective_published_at = payload.published_at.astimezone(timezone.utc)
        else:
            effective_published_at = now

    # Reject already-expired deadlines when publishing a new assignment
    if payload.due_at is not None:
        due_utc = (
            payload.due_at.astimezone(timezone.utc)
            if payload.due_at.tzinfo is not None
            else None
        )
        if due_utc is None or due_utc <= now:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Submission deadline must be a valid future timezone-aware timestamp.",
            )
        if effective_published_at is not None and due_utc <= effective_published_at:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Submission deadline must be strictly after the publication date.",
            )

    try:
        assignment = Assignment(
            assignment_id=assignment_id,
            teacher_id=teacher.actor_id,
            title=payload.title,
            description=payload.description,
            subject=payload.subject or classroom.subject,
            topic=payload.topic,
            assessment_instructions=payload.assessment_instructions,
            academic_year=payload.academic_year,
            questions=[
                AssignmentQuestion(
                    question_id=q.question_id,
                    prompt=q.prompt,
                    max_marks=q.max_marks,
                    rubric_version_id=q.rubric_version_id,
                    rubric=q.rubric,
                )
                for q in payload.questions
            ],
            total_max_marks=payload.total_max_marks,
            rubric_version_id=payload.rubric_version_id,
            classroom_id=payload.classroom_id,
            created_at=now,
            published_at=effective_published_at,
            due_at=payload.due_at,
            due_timezone=payload.due_timezone,
            allow_late_submissions=payload.allow_late_submissions,
            allow_resubmission=payload.allow_resubmission,
            status=payload.status,
        )
    except ValidationError as exc:
        reasons = "; ".join(
            f"{'.'.join(str(p) for p in err.get('loc', ()))}: {err.get('msg', 'invalid')}"
            if err.get("loc")
            else str(err.get("msg", "invalid"))
            for err in exc.errors()[:3]
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Assignment validation failed: {reasons}",
        ) from exc

    repo = AssignmentRepository(db)
    created = repo.create(assignment, source_document_ref=source_ref)

    if created.status == AssignmentStatus.OPEN:
        try:
            AssignmentReminderService(db).schedule_for_assignment(created, now=now)
        except Exception:
            logger.exception(
                "Assignment reminder scheduling failed for %s; assignment remains published.",
                created.assignment_id,
            )
        try:
            GuardianNotificationService(db).dispatch_for_assignment(
                created,
                email_service=email_service,
                whatsapp_service=whatsapp_service,
                frontend_base_url=app_settings.FRONTEND_BASE_URL,
                now=now,
            )
        except Exception:
            logger.exception(
                "Guardian notification dispatch failed after assignment %s publish; assignment remains published.",
                created.assignment_id,
            )

    return AssignmentResponse.from_domain(
        created,
        has_source_document=source_ref is not None,
    )


@router.get(
    "/{assignment_id}/source-document",
    summary="Download Original Assignment Question PDF",
)
def download_assignment_source_document(
    assignment_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
    storage: LocalDocumentStorage = Depends(get_document_storage),
) -> Response:
    """Return the preserved original question PDF for the owning teacher or enrolled student."""
    repo = AssignmentRepository(db)
    assignment = repo.get_by_id(assignment_id)
    if assignment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assignment not found.",
        )
    if actor.role == ActorRole.TEACHER:
        if assignment.teacher_id != actor.actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the owning teacher may access the source assignment PDF.",
            )
    else:
        if assignment.status != AssignmentStatus.OPEN or not repo.is_student_enrolled_for_assignment(
            assignment, actor.actor_id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access this assignment's source document.",
            )
    storage_key = repo.get_source_document_ref(assignment_id)
    if not storage_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No source PDF is attached to this assignment.",
        )
    content = storage.retrieve(storage_key)
    ext = Path(storage_key).suffix.lower()
    ext_to_mime = {
        ".pdf": "application/pdf",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
        ".tiff": "image/tiff",
        ".gif": "image/gif",
        ".heic": "image/heic",
    }
    media_type = ext_to_mime.get(ext, "application/pdf")
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'inline; filename="{assignment_id}_source{ext or ".pdf"}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


def _compute_student_state(
    assignment: Assignment,
    *,
    has_submitted: bool,
    now: datetime,
) -> str:
    if has_submitted:
        return "submitted"
    if assignment.status in (AssignmentStatus.CLOSED, AssignmentStatus.ARCHIVED):
        return "closed"
    if assignment.published_at is not None and assignment.published_at > now:
        return "upcoming"
    if assignment.due_at is not None and now > assignment.due_at:
        return "overdue" if assignment.allow_late_submissions else "closed"
    return "open"


@router.get(
    "",
    response_model=AssignmentListResponse,
    summary="List Assignments",
)
def list_assignments(
    status_filter: AssignmentStatus | None = None,
    classroom_id: str | None = None,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> AssignmentListResponse:
    """List assignments visible to the authenticated actor."""
    repo = AssignmentRepository(db)
    submitted_ids: set[str] = set()
    now = datetime.now(timezone.utc)
    if actor.role == ActorRole.TEACHER:
        if classroom_id is not None:
            cls = ClassroomRepository(db).get_by_id(classroom_id)
            if cls is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Classroom not found.",
                )
            if cls.teacher_id != actor.actor_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Not authorized to view assignments for another teacher's classroom.",
                )
        items = repo.list(
            teacher_id=actor.actor_id,
            classroom_id=classroom_id,
            status=status_filter,
        )
    else:
        if status_filter is not None and status_filter != AssignmentStatus.OPEN:
            items = []
        else:
            items = repo.list_visible_to_student(
                actor.actor_id,
                classroom_id=classroom_id,
            )
            submitted_ids = {
                s.assignment_id
                for s in SubmissionRepository(db).list_by_student(actor.actor_id)
            }
    return AssignmentListResponse(
        items=[
            AssignmentResponse.from_domain(
                item,
                has_source_document=repo.get_source_document_ref(item.assignment_id) is not None,
                student_state=(
                    _compute_student_state(
                        item,
                        has_submitted=item.assignment_id in submitted_ids,
                        now=now,
                    )
                    if actor.role == ActorRole.STUDENT
                    else None
                ),
            )
            for item in items
        ],
        total=len(items),
    )


@router.get(
    "/{assignment_id}",
    response_model=AssignmentResponse,
    summary="Get Assignment Details",
)
def get_assignment(
    assignment_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> AssignmentResponse:
    """Retrieve an assignment if the actor is authorized to view it."""
    repo = AssignmentRepository(db)
    assignment = repo.get_by_id(assignment_id)
    if assignment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assignment not found.",
        )

    if actor.role == ActorRole.TEACHER:
        if assignment.teacher_id != actor.actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access another teacher's assignment.",
            )
    else:
        sub_repo = SubmissionRepository(db)
        student_subs = sub_repo.list_by_student(actor.actor_id)
        has_submitted = any(s.assignment_id == assignment_id for s in student_subs)
        if not has_submitted:
            if assignment.status != AssignmentStatus.OPEN:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Assignment is not currently available.",
                )
            if not repo.is_student_enrolled_for_assignment(assignment, actor.actor_id):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You are not enrolled in this assignment's classroom.",
                )

    return AssignmentResponse.from_domain(
        assignment,
        has_source_document=repo.get_source_document_ref(assignment_id) is not None,
    )


@router.patch(
    "/{assignment_id}/status",
    response_model=AssignmentResponse,
    summary="Update Assignment Availability",
)
def update_assignment_status(
    assignment_id: str,
    payload: AssignmentStatusUpdateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
    email_service: EmailDeliveryProvider = Depends(get_email_delivery_service),
    whatsapp_service: WhatsAppDeliveryProvider = Depends(get_whatsapp_delivery_service),
    app_settings: Settings = Depends(get_app_settings),
) -> AssignmentResponse:
    """Update assignment availability (owning teacher only); notifies enrolled students on publish."""
    repo = AssignmentRepository(db)
    existing = repo.get_by_id(assignment_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assignment not found.",
        )
    if existing.teacher_id != teacher.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owning teacher may modify this assignment.",
        )

    now = datetime.now(timezone.utc)
    if (
        payload.status == AssignmentStatus.OPEN
        and existing.status == AssignmentStatus.DRAFT
        and existing.due_at is not None
        and existing.due_at <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Cannot publish an assignment whose submission deadline has already passed.",
        )

    updated = repo.update_status(assignment_id, payload.status, now=now)

    if updated.status == AssignmentStatus.OPEN:
        try:
            AssignmentReminderService(db).schedule_for_assignment(updated, now=now)
        except Exception:
            logger.exception(
                "Assignment reminder scheduling failed on status open for %s.",
                updated.assignment_id,
            )
        try:
            GuardianNotificationService(db).dispatch_for_assignment(
                updated,
                email_service=email_service,
                whatsapp_service=whatsapp_service,
                frontend_base_url=app_settings.FRONTEND_BASE_URL,
                now=now,
            )
        except Exception:
            logger.exception(
                "Guardian notification dispatch failed after assignment %s status publish; assignment remains published.",
                updated.assignment_id,
            )
    elif updated.status in (AssignmentStatus.CLOSED, AssignmentStatus.ARCHIVED):
        try:
            AssignmentReminderService(db).cancel_for_assignment(
                updated.assignment_id,
                reason=f"Assignment status changed to {updated.status.value}.",
                now=now,
            )
        except Exception:
            logger.exception("Failed cancelling reminders for closed assignment %s.", updated.assignment_id)

    return AssignmentResponse.from_domain(
        updated,
        has_source_document=repo.get_source_document_ref(assignment_id) is not None,
    )
