"""Teacher review queue, review package, review submission, approval, and release endpoints."""

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import ValidationError

from app.api.dependencies import (
    ActorContext,
    get_db_manager,
    get_document_storage,
    require_teacher,
)
from app.domain import Assignment, StudentSubmission, SubmissionStatus, TeacherReviewDecision
from app.persistence import (
    AssignmentRepository,
    ClassroomRepository,
    DatabaseManager,
    LocalDocumentStorage,
    StudentProfileRepository,
    SubmissionRepository,
    TeacherReviewRepository,
)
from app.schemas.assignment_api import (
    AssignmentResponse,
    StudentResultResponse,
    SubmissionTeacherResponse,
    TeacherReleaseResponse,
    TeacherReviewPackageResponse,
    TeacherReviewSubmitRequest,
    TeacherSubmissionListResponse,
)

router = APIRouter(prefix="/teacher", tags=["Teacher Review"])

_REVIEW_QUEUE_STATUSES: frozenset[SubmissionStatus] = frozenset(
    {
        SubmissionStatus.SUBMITTED,
        SubmissionStatus.READY_FOR_TEACHER_REVIEW,
        SubmissionStatus.NEEDS_MANUAL_TRANSCRIPTION,
        SubmissionStatus.EVALUATION_UNAVAILABLE,
        SubmissionStatus.REVIEW_IN_PROGRESS,
    }
)


def _authorize_teacher_submission(
    db: DatabaseManager,
    submission_id: str,
    teacher: ActorContext,
) -> tuple[Assignment, StudentSubmission]:
    sub_repo = SubmissionRepository(db)
    submission = sub_repo.get_by_id(submission_id)
    if submission is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Submission not found.",
        )
    assign_repo = AssignmentRepository(db)
    assignment = assign_repo.get_by_id(submission.assignment_id)
    if assignment is None or assignment.teacher_id != teacher.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to review submissions for another teacher's assignment.",
        )
    return assignment, submission


@router.get(
    "/review-queue",
    response_model=TeacherSubmissionListResponse,
    summary="Get Teacher Review Queue",
)
def get_teacher_review_queue(
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> TeacherSubmissionListResponse:
    """Return pending submissions across all assignments owned by the authenticated teacher."""
    assign_repo = AssignmentRepository(db)
    sub_repo = SubmissionRepository(db)
    assignments = assign_repo.list(teacher_id=teacher.actor_id)
    queue: list[SubmissionTeacherResponse] = []
    for assignment in assignments:
        for sub in sub_repo.list_by_assignment(assignment.assignment_id):
            if sub.status in _REVIEW_QUEUE_STATUSES:
                queue.append(SubmissionTeacherResponse.from_domain(sub))
    return TeacherSubmissionListResponse(items=queue, total=len(queue))


@router.get(
    "/submissions/{submission_id}/review-package",
    response_model=TeacherReviewPackageResponse,
    summary="Get Submission Review Package",
)
def get_review_package(
    submission_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
    storage: LocalDocumentStorage = Depends(get_document_storage),
) -> TeacherReviewPackageResponse:
    """Retrieve the assignment context, document metadata, and provisional evaluation evidence."""
    assignment, submission = _authorize_teacher_submission(db, submission_id, teacher)
    sub_repo = SubmissionRepository(db)
    doc_ref = sub_repo.get_document_ref(submission_id)
    analysis_evidence = sub_repo.get_analysis_evidence(submission_id)
    structured_feedback = TeacherReviewRepository(db).get_structured_feedback(submission_id)
    profile = StudentProfileRepository(db).get_by_actor_id(submission.student_id)
    cls = (
        ClassroomRepository(db).get_by_id(assignment.classroom_id)
        if assignment.classroom_id
        else None
    )
    return TeacherReviewPackageResponse(
        assignment=AssignmentResponse.from_domain(assignment),
        submission=SubmissionTeacherResponse.from_domain(submission),
        student_name=profile.display_name if profile else submission.student_id,
        student_code=profile.student_code if profile else None,
        classroom_name=cls.name if cls else None,
        analysis_evidence=analysis_evidence,
        structured_feedback=structured_feedback,
        original_document_stored=storage.exists(doc_ref),
    )


@router.get(
    "/submissions/{submission_id}/document",
    summary="Retrieve Original Student Document (Teacher)",
)
def get_teacher_submission_document(
    submission_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
    storage: LocalDocumentStorage = Depends(get_document_storage),
) -> Response:
    """Download the original student PDF or image for an authorized teacher review."""
    _, submission = _authorize_teacher_submission(db, submission_id, teacher)
    storage_key = SubmissionRepository(db).get_document_ref(submission_id)
    if not storage_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Original document is not available in storage.",
        )
    content = storage.retrieve(storage_key)
    safe_name = (
        submission.document_metadata.filename.replace('"', "")
        .replace("\r", "")
        .replace("\n", "")
        or "submission"
    )
    return Response(
        content=content,
        media_type=submission.document_metadata.mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/submissions/{submission_id}/review/start",
    response_model=SubmissionTeacherResponse,
    summary="Start Teacher Review",
)
def start_teacher_review_endpoint(
    submission_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> SubmissionTeacherResponse:
    """Transition an authorized submission into `review_in_progress`."""
    _authorize_teacher_submission(db, submission_id, teacher)
    sub_repo = SubmissionRepository(db)
    updated = sub_repo.begin_teacher_review(
        submission_id,
        teacher_id=teacher.actor_id,
        started_at=datetime.now(timezone.utc),
    )
    return SubmissionTeacherResponse.from_domain(updated)


@router.post(
    "/submissions/{submission_id}/review",
    response_model=SubmissionTeacherResponse,
    summary="Submit Teacher Review",
)
def submit_teacher_review_endpoint(
    submission_id: str,
    payload: TeacherReviewSubmitRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> SubmissionTeacherResponse:
    """Save teacher OCR corrections, confirmed marks, and feedback without releasing."""
    _authorize_teacher_submission(db, submission_id, teacher)
    now = datetime.now(timezone.utc)
    review_id = payload.review_id or f"rev_{uuid4().hex[:12]}"
    try:
        decision = TeacherReviewDecision(
            review_id=review_id,
            submission_id=submission_id,
            teacher_id=teacher.actor_id,
            ocr_corrections=payload.ocr_corrections,
            question_adjustments=payload.question_adjustments,
            confirmed_total_marks=payload.confirmed_total_marks,
            max_marks=payload.max_marks,
            teacher_feedback=payload.teacher_feedback,
            reviewed_at=now,
            is_approved=False,
            is_released=False,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Teacher review decision failed domain validation.",
        ) from exc

    review_repo = TeacherReviewRepository(db)
    updated = review_repo.save_review(
        submission_id,
        decision,
        updated_at=now,
        structured_feedback=payload.structured_feedback,
    )
    return SubmissionTeacherResponse.from_domain(updated)


@router.post(
    "/submissions/{submission_id}/review/reopen",
    response_model=SubmissionTeacherResponse,
    summary="Reopen or Reject Suggested Evaluation Before Publication",
)
def reopen_teacher_review_endpoint(
    submission_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> SubmissionTeacherResponse:
    """Reopen a reviewed/unreleased submission for revision (clears prior approval)."""
    _authorize_teacher_submission(db, submission_id, teacher)
    review_repo = TeacherReviewRepository(db)
    updated = review_repo.reopen_review(
        submission_id,
        teacher_id=teacher.actor_id,
        reopened_at=datetime.now(timezone.utc),
    )
    return SubmissionTeacherResponse.from_domain(updated)


@router.post(
    "/submissions/{submission_id}/review/approve",
    response_model=SubmissionTeacherResponse,
    summary="Approve Teacher Review",
)
def approve_teacher_review_endpoint(
    submission_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> SubmissionTeacherResponse:
    """Explicitly approve a completed teacher review (does not release to student)."""
    _authorize_teacher_submission(db, submission_id, teacher)
    review_repo = TeacherReviewRepository(db)
    updated = review_repo.approve_review(
        submission_id,
        teacher_id=teacher.actor_id,
        approved_at=datetime.now(timezone.utc),
    )
    return SubmissionTeacherResponse.from_domain(updated)


@router.post(
    "/submissions/{submission_id}/review/release",
    response_model=TeacherReleaseResponse,
    summary="Release Approved Result",
)
def release_teacher_review_endpoint(
    submission_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> TeacherReleaseResponse:
    """Atomically release an approved teacher review to the student."""
    _authorize_teacher_submission(db, submission_id, teacher)
    review_repo = TeacherReviewRepository(db)
    released_sub, released_result = review_repo.release_result(
        submission_id,
        teacher_id=teacher.actor_id,
        released_at=datetime.now(timezone.utc),
    )
    return TeacherReleaseResponse(
        submission=SubmissionTeacherResponse.from_domain(released_sub),
        released_result=StudentResultResponse.from_domain(released_result),
    )
