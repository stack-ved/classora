"""Student submission upload and retrieval endpoints."""

from datetime import datetime, timedelta, timezone
import hashlib
import io
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from PIL import Image, ImageOps
import pymupdf

from app.api.dependencies import (
    ActorContext,
    ActorRole,
    get_app_settings,
    get_current_actor,
    get_db_manager,
    get_document_storage,
    get_ocr_provider,
    require_student,
    require_teacher,
)
from app.core.config import Settings
from app.document_processing import (
    DocumentFormat,
    extract_document_pages,
    validate_document,
)
from app.domain import SubmissionDocumentMetadata, SubmissionStatus
from app.evaluation.assignment_workflow import (
    AssignmentWorkflowResult,
    AssignmentWorkflowStatus,
    prepare_assignment_for_teacher_review,
)
from app.integrations.ocr import OCRProvider
from app.ai_evaluation import AIEvaluationRepository
from app.persistence import (
    AssignmentRepository,
    DatabaseManager,
    LocalDocumentStorage,
    StudentProfileRepository,
    SubmissionRepository,
)
from app.persistence.assignment_reminder_service import AssignmentReminderService
from app.schemas.assignment_api import (
    StudentSubmissionListResponse,
    SubmissionStudentResponse,
    SubmissionTeacherResponse,
    SubmissionUploadResponse,
    TeacherSubmissionListResponse,
)

router = APIRouter(tags=["Submissions"])


def _sanitize_upload_filename(raw_filename: str | None) -> str:
    if not raw_filename:
        return "submission.bin"
    name = Path(raw_filename).name.strip()
    if not name or ".." in name:
        return "submission.bin"
    return name[:255]


def _bundle_ordered_images_to_pdf(image_items: list[tuple[bytes, DocumentFormat]]) -> bytes:
    """Combine multiple validated student answer-sheet images into an ordered, lossless multi-page PDF.

    Applies EXIF orientation correction and preserves full image resolution.
    """
    pdf = pymupdf.open()
    try:
        for raw, src_fmt in image_items:
            with Image.open(io.BytesIO(raw)) as img:
                if src_fmt == DocumentFormat.GIF and getattr(img, "n_frames", 1) > 1:
                    img.seek(0)
                oriented = ImageOps.exif_transpose(img)
                rgb = oriented.convert("RGB")
                try:
                    w, h = rgb.size
                    buf = io.BytesIO()
                    rgb.save(buf, format="PNG")
                    png_bytes = buf.getvalue()
                finally:
                    rgb.close()
                    if oriented is not img:
                        oriented.close()
            page = pdf.new_page(width=float(w), height=float(h))
            page.insert_image(pymupdf.Rect(0, 0, float(w), float(h)), stream=png_bytes)
        return pdf.tobytes()
    finally:
        pdf.close()


@router.post(
    "/assignments/{assignment_id}/submissions",
    response_model=SubmissionUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit Assignment Document (PDF, Single Image, or Multiple Images)",
)
async def submit_assignment_document(
    assignment_id: str,
    file: UploadFile | None = File(default=None),
    files: list[UploadFile] | None = File(default=None),
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
    storage: LocalDocumentStorage = Depends(get_document_storage),
    ocr_provider: OCRProvider | None = Depends(get_ocr_provider),
    app_settings: Settings = Depends(get_app_settings),
) -> SubmissionUploadResponse:
    """Validate and persist a student document submission (PDF, single image, or ordered multi-image set)."""
    assign_repo = AssignmentRepository(db)
    assignment = assign_repo.get_by_id(assignment_id)
    if assignment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assignment not found.",
        )

    if not assign_repo.is_student_enrolled_for_assignment(assignment, student.actor_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must be enrolled in this assignment's classroom to submit work.",
        )

    # Enforce verified student identity (full name, roll number, class, academic year)
    profile = StudentProfileRepository(db).get_by_actor_id(student.actor_id)
    if profile is None or not profile.is_identity_complete:
        missing = profile.missing_identity_fields if profile is not None else [
            "full_name",
            "roll_number",
            "class_name",
            "academic_year",
        ]
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Complete your student profile before submitting assignments. "
                f"Missing required field(s): {', '.join(missing)}."
            ),
        )

    uploaded_files: list[UploadFile] = []
    if file is not None:
        uploaded_files.append(file)
    if files:
        uploaded_files.extend(files)

    if not uploaded_files:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please upload a PDF or one or more answer-sheet images.",
        )

    if len(uploaded_files) == 1:
        single = uploaded_files[0]
        raw_bytes = await single.read()
        safe_filename = _sanitize_upload_filename(single.filename)

        validation = validate_document(
            raw_bytes,
            filename=safe_filename,
            content_type=single.content_type,
            max_file_size_bytes=app_settings.MAX_UPLOAD_FILE_SIZE_BYTES,
            max_pdf_pages=app_settings.MAX_PDF_PAGES,
            max_image_width=app_settings.MAX_IMAGE_WIDTH,
            max_image_height=app_settings.MAX_IMAGE_HEIGHT,
            max_image_pixels=app_settings.MAX_IMAGE_PIXELS,
        )
        if not validation.is_valid or validation.detected_format is None or validation.detected_mime_type is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=validation.message,
            )
    else:
        if len(uploaded_files) > app_settings.MAX_PDF_PAGES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"You can upload at most {app_settings.MAX_PDF_PAGES} images per submission.",
            )
        validated_images: list[tuple[bytes, DocumentFormat]] = []
        total_raw_size = 0
        first_stem = Path(_sanitize_upload_filename(uploaded_files[0].filename)).stem or "answer_sheet"
        for idx, up in enumerate(uploaded_files, start=1):
            item_bytes = await up.read()
            total_raw_size += len(item_bytes)
            if total_raw_size > app_settings.MAX_UPLOAD_FILE_SIZE_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        f"Combined upload size exceeds the maximum limit of "
                        f"{app_settings.MAX_UPLOAD_FILE_SIZE_BYTES // (1024 * 1024)} MB."
                    ),
                )
            item_name = _sanitize_upload_filename(up.filename)
            item_val = validate_document(
                item_bytes,
                filename=item_name,
                content_type=up.content_type,
                max_file_size_bytes=app_settings.MAX_UPLOAD_FILE_SIZE_BYTES,
                max_pdf_pages=app_settings.MAX_PDF_PAGES,
                max_image_width=app_settings.MAX_IMAGE_WIDTH,
                max_image_height=app_settings.MAX_IMAGE_HEIGHT,
                max_image_pixels=app_settings.MAX_IMAGE_PIXELS,
            )
            if not item_val.is_valid or item_val.detected_format is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Image #{idx} ({item_name}): {item_val.message}",
                )
            if item_val.detected_format == DocumentFormat.PDF:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Upload either a single PDF file or multiple answer-sheet images (not mixed PDFs and images).",
                )
            validated_images.append((item_bytes, item_val.detected_format))

        raw_bytes = _bundle_ordered_images_to_pdf(validated_images)
        safe_filename = f"{first_stem}_{len(validated_images)}_pages.pdf"[:255]
        validation = validate_document(
            raw_bytes,
            filename=safe_filename,
            content_type="application/pdf",
            max_file_size_bytes=max(app_settings.MAX_UPLOAD_FILE_SIZE_BYTES * 2, len(raw_bytes)),
            max_pdf_pages=app_settings.MAX_PDF_PAGES,
            max_image_width=app_settings.MAX_IMAGE_WIDTH,
            max_image_height=app_settings.MAX_IMAGE_HEIGHT,
            max_image_pixels=app_settings.MAX_IMAGE_PIXELS,
        )
        if not validation.is_valid or validation.detected_format is None or validation.detected_mime_type is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=validation.message,
            )

    doc_hash = hashlib.sha256(raw_bytes).hexdigest()
    doc_metadata = SubmissionDocumentMetadata(
        filename=safe_filename,
        source_format=validation.detected_format,
        mime_type=validation.detected_mime_type,
        file_size_bytes=validation.file_size_bytes,
        page_count=validation.page_count or 1,
        document_sha256=doc_hash,
    )

    now = datetime.now(timezone.utc)
    submission_id = f"sub_{uuid4().hex[:12]}"
    sub_repo = SubmissionRepository(db)

    # Persist original validated bytes under an opaque server-controlled storage key.
    # If DB persistence fails (e.g., closed assignment, duplicate submission, DB error),
    # remove the newly written file immediately to avoid unmanaged orphans.
    storage_key = storage.store(raw_bytes, validation.detected_format)
    try:
        submission = sub_repo.create_submission(
            assignment_id,
            submission_id=submission_id,
            student_id=student.actor_id,
            document_metadata=doc_metadata,
            submitted_at=now,
            document_ref=storage_key,
        )
    except Exception:
        storage.delete(storage_key)
        raise

    # Immediately cancel pending missing-assignment guardian reminders for this student
    try:
        AssignmentReminderService(db).cancel_pending_for_submission(
            assignment_id, student.actor_id, now=now
        )
    except Exception:
        pass

    # Transition to processing and run provisional workflow (OCR failure never destroys submission)
    t_proc = now + timedelta(microseconds=1)
    sub_repo.start_processing(submission.submission_id, updated_at=t_proc)

    rubric = next((q.rubric for q in assignment.questions if q.rubric is not None), None)
    warnings: list[str] = []

    if ocr_provider is not None and rubric is not None:
        workflow_result = prepare_assignment_for_teacher_review(
            raw_bytes,
            validation,
            rubric,
            ocr_provider,
            submission_id=submission.submission_id,
            render_dpi=app_settings.PDF_RENDER_DPI,
            max_pdf_pages=app_settings.MAX_PDF_PAGES,
            max_image_width=app_settings.MAX_IMAGE_WIDTH,
            max_image_height=app_settings.MAX_IMAGE_HEIGHT,
            max_image_pixels=app_settings.MAX_IMAGE_PIXELS,
        )
        if workflow_result.review_package is not None:
            warnings.extend(workflow_result.review_package.document_warnings)
            warnings.extend(workflow_result.review_package.ocr_warnings)
        if workflow_result.status == AssignmentWorkflowStatus.OCR_FAILED:
            warnings.append(
                "Automated OCR was unavailable; submission is queued for manual teacher review."
            )
    else:
        reason = (
            "No OCR provider configured; submission queued for teacher review."
            if ocr_provider is None
            else (
                "No formal single-question rubric attached; per-question evaluation uses question marks and instructions in Smart Review (or manual teacher review)."
                if app_settings.ENABLE_AI_EVALUATION_ENGINE
                else "No formal rubric attached; open Smart Review or enter marking criteria and teacher-confirmed marks per question."
            )
        )
        warnings.append(reason)
        workflow_result = AssignmentWorkflowResult(
            submission_id=submission.submission_id,
            status=AssignmentWorkflowStatus.OCR_FAILED,
            review_package=None,
            error_code="automated_evaluation_unavailable",
            explanation=reason,
        )

    t_done = t_proc + timedelta(microseconds=1)
    final_sub = sub_repo.record_workflow_preparation(
        submission.submission_id,
        workflow_result,
        updated_at=t_done,
    )

    # Feature-flagged persistent AI Evaluation job enqueueing (never blocks or fails submission)
    if app_settings.ENABLE_AI_EVALUATION_ENGINE:
        try:
            prof = StudentProfileRepository(db).get_by_actor_id(student.actor_id)
            AIEvaluationRepository(db).enqueue_job(
                submission_id=final_sub.submission_id,
                assignment_id=assignment.assignment_id,
                student_actor_id=student.actor_id,
                student_profile_id=prof.profile_id if prof else None,
                teacher_id=assignment.teacher_id,
                classroom_id=assignment.classroom_id,
                subject=assignment.subject,
                model_name=app_settings.AI_EVALUATION_MODEL,
                actor_id=student.actor_id,
                now=t_done,
            )
        except Exception:
            pass

    return SubmissionUploadResponse(
        submission=SubmissionStudentResponse.from_domain(final_sub),
        warnings=warnings,
    )


@router.get(
    "/submissions/{submission_id}",
    response_model=SubmissionTeacherResponse | SubmissionStudentResponse,
    summary="Get Submission",
)
def get_submission(
    submission_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> SubmissionTeacherResponse | SubmissionStudentResponse:
    """Retrieve a submission with role-appropriate visibility."""
    sub_repo = SubmissionRepository(db)
    submission = sub_repo.get_by_id(submission_id)
    if submission is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Submission not found.",
        )

    if actor.role == ActorRole.STUDENT:
        if submission.student_id != actor.actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access another student's submission.",
            )
        return SubmissionStudentResponse.from_domain(submission)

    assign_repo = AssignmentRepository(db)
    assignment = assign_repo.get_by_id(submission.assignment_id)
    if assignment is None or assignment.teacher_id != actor.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access submissions for another teacher's assignment.",
        )
    return SubmissionTeacherResponse.from_domain(submission)


@router.get(
    "/assignments/{assignment_id}/submissions",
    response_model=TeacherSubmissionListResponse,
    summary="List Assignment Submissions (Teacher)",
)
def list_assignment_submissions(
    assignment_id: str,
    status_filter: SubmissionStatus | None = None,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> TeacherSubmissionListResponse:
    """Retrieve all submissions for a teacher's assignment."""
    assign_repo = AssignmentRepository(db)
    assignment = assign_repo.get_by_id(assignment_id)
    if assignment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assignment not found.",
        )
    if assignment.teacher_id != teacher.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view submissions for another teacher's assignment.",
        )

    sub_repo = SubmissionRepository(db)
    items = sub_repo.list_by_assignment(assignment_id, status=status_filter)
    return TeacherSubmissionListResponse(
        items=[SubmissionTeacherResponse.from_domain(s) for s in items],
        total=len(items),
    )


@router.get(
    "/students/me/submissions",
    response_model=StudentSubmissionListResponse,
    summary="List My Submissions (Student)",
)
def list_my_submissions(
    status_filter: SubmissionStatus | None = None,
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> StudentSubmissionListResponse:
    """Retrieve the authenticated student's own submissions (without provisional marks)."""
    sub_repo = SubmissionRepository(db)
    items = sub_repo.list_by_student(student.actor_id, status=status_filter)
    return StudentSubmissionListResponse(
        items=[SubmissionStudentResponse.from_domain(s) for s in items],
        total=len(items),
    )


def _safe_download_filename(filename: str) -> str:
    cleaned = filename.replace('"', "").replace("\r", "").replace("\n", "")
    return cleaned or "submission"


@router.get(
    "/submissions/{submission_id}/document",
    summary="Download Original Submission Document",
)
def download_submission_document(
    submission_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
    storage: LocalDocumentStorage = Depends(get_document_storage),
) -> Response:
    """Return the original uploaded document bytes for the owning student or owning teacher."""
    sub_repo = SubmissionRepository(db)
    submission = sub_repo.get_by_id(submission_id)
    if submission is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Submission not found.",
        )

    if actor.role == ActorRole.STUDENT:
        if submission.student_id != actor.actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access another student's document.",
            )
    else:
        assign_repo = AssignmentRepository(db)
        assignment = assign_repo.get_by_id(submission.assignment_id)
        if assignment is None or assignment.teacher_id != actor.actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access documents for another teacher's assignment.",
            )

    storage_key = sub_repo.get_document_ref(submission_id)
    if not storage_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Original document is not available in storage.",
        )

    content = storage.retrieve(storage_key)
    safe_name = _safe_download_filename(submission.document_metadata.filename)
    return Response(
        content=content,
        media_type=submission.document_metadata.mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/submissions/{submission_id}/pages/{page_number}",
    summary="Render a Specific Submission Page as a Crisp PNG Image",
)
def get_submission_page_image(
    submission_id: str,
    page_number: int,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
    storage: LocalDocumentStorage = Depends(get_document_storage),
    app_settings: Settings = Depends(get_app_settings),
) -> Response:
    """Return a 1-indexed PNG preview image for any page of a PDF or image submission."""
    if page_number < 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="page_number must be >= 1.",
        )
    sub_repo = SubmissionRepository(db)
    submission = sub_repo.get_by_id(submission_id)
    if submission is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Submission not found.",
        )
    if actor.role == ActorRole.STUDENT:
        if submission.student_id != actor.actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access another student's document.",
            )
    else:
        assign_repo = AssignmentRepository(db)
        assignment = assign_repo.get_by_id(submission.assignment_id)
        if assignment is None or assignment.teacher_id != actor.actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access documents for another teacher's assignment.",
            )

    storage_key = sub_repo.get_document_ref(submission_id)
    if not storage_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Original document is not available in storage.",
        )
    raw_bytes = storage.retrieve(storage_key)
    val = validate_document(
        raw_bytes,
        filename=submission.document_metadata.filename,
        content_type=submission.document_metadata.mime_type,
        max_file_size_bytes=max(app_settings.MAX_UPLOAD_FILE_SIZE_BYTES * 2, len(raw_bytes)),
        max_pdf_pages=app_settings.MAX_PDF_PAGES,
        max_image_width=app_settings.MAX_IMAGE_WIDTH,
        max_image_height=app_settings.MAX_IMAGE_HEIGHT,
        max_image_pixels=app_settings.MAX_IMAGE_PIXELS,
    )
    if not val.is_valid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=val.message,
        )
    extraction = extract_document_pages(
        raw_bytes,
        val,
        render_dpi=app_settings.PDF_RENDER_DPI,
        max_pdf_pages=app_settings.MAX_PDF_PAGES,
        max_image_width=app_settings.MAX_IMAGE_WIDTH,
        max_image_height=app_settings.MAX_IMAGE_HEIGHT,
        max_image_pixels=app_settings.MAX_IMAGE_PIXELS,
    )
    if page_number > len(extraction.pages):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Page {page_number} does not exist (document has {len(extraction.pages)} page(s)).",
        )
    page = extraction.pages[page_number - 1]
    media_type = "image/jpeg" if page.image_format == DocumentFormat.JPEG else "image/png"
    return Response(
        content=page.image_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'inline; filename="page_{page_number}.png"',
            "X-Content-Type-Options": "nosniff",
        },
    )
