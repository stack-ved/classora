"""Explicit submission lifecycle state machine and teacher-authority domain transitions.

Enforces NyayaMath AI's core workflow invariants:
1. Students can submit only to an OPEN assignment on or before any deadline (and without
   duplicating an existing submission for the same assignment).
2. Completing OCR or provisional evaluation NEVER marks a submission as reviewed or released.
3. Failed or ambiguous OCR keeps the submission eligible for manual teacher review.
4. A teacher must explicitly begin review, record confirmed marks & feedback, approve the
   review, and release the result.
5. Releasing a result never mutates the original submission metadata or erases provisional
   evaluation evidence.
6. Students cannot construct or access a result view before explicit teacher release.
"""

from collections.abc import Iterable
from datetime import datetime

from app.domain.models import (
    Assignment,
    AssignmentStatus,
    DomainRuleViolationError,
    ProvisionalEvaluationSummary,
    StudentQuestionResult,
    StudentReleasedResult,
    StudentSubmission,
    SubmissionDocumentMetadata,
    SubmissionStatus,
    TeacherReviewDecision,
    _MARKS_TOLERANCE,
    _require_timezone_aware,
)
from app.evaluation.assignment_workflow import (
    AssignmentWorkflowResult,
    AssignmentWorkflowStatus,
)

VALID_SUBMISSION_TRANSITIONS: dict[SubmissionStatus, frozenset[SubmissionStatus]] = {
    SubmissionStatus.SUBMITTED: frozenset(
        {
            SubmissionStatus.PROCESSING,
            SubmissionStatus.REVIEW_IN_PROGRESS,
        }
    ),
    SubmissionStatus.PROCESSING: frozenset(
        {
            SubmissionStatus.READY_FOR_TEACHER_REVIEW,
            SubmissionStatus.NEEDS_MANUAL_TRANSCRIPTION,
            SubmissionStatus.EVALUATION_UNAVAILABLE,
        }
    ),
    SubmissionStatus.READY_FOR_TEACHER_REVIEW: frozenset(
        {
            SubmissionStatus.REVIEW_IN_PROGRESS,
        }
    ),
    SubmissionStatus.NEEDS_MANUAL_TRANSCRIPTION: frozenset(
        {
            SubmissionStatus.REVIEW_IN_PROGRESS,
        }
    ),
    SubmissionStatus.EVALUATION_UNAVAILABLE: frozenset(
        {
            SubmissionStatus.REVIEW_IN_PROGRESS,
        }
    ),
    SubmissionStatus.REVIEW_IN_PROGRESS: frozenset(
        {
            SubmissionStatus.REVIEWED,
        }
    ),
    SubmissionStatus.REVIEWED: frozenset(
        {
            SubmissionStatus.RELEASED,
            SubmissionStatus.REVIEW_IN_PROGRESS,
        }
    ),
    SubmissionStatus.RELEASED: frozenset(),
}

_WORKFLOW_TO_SUBMISSION_STATUS: dict[AssignmentWorkflowStatus, SubmissionStatus] = {
    AssignmentWorkflowStatus.EVALUATION_READY_FOR_REVIEW: SubmissionStatus.READY_FOR_TEACHER_REVIEW,
    AssignmentWorkflowStatus.NEEDS_MANUAL_TRANSCRIPTION: SubmissionStatus.NEEDS_MANUAL_TRANSCRIPTION,
    AssignmentWorkflowStatus.EVALUATION_UNAVAILABLE: SubmissionStatus.EVALUATION_UNAVAILABLE,
    AssignmentWorkflowStatus.OCR_FAILED: SubmissionStatus.EVALUATION_UNAVAILABLE,
    AssignmentWorkflowStatus.DOCUMENT_PREPARATION_FAILED: SubmissionStatus.EVALUATION_UNAVAILABLE,
    AssignmentWorkflowStatus.INVALID_INPUT: SubmissionStatus.EVALUATION_UNAVAILABLE,
}


def is_valid_transition(current: SubmissionStatus, target: SubmissionStatus) -> bool:
    """Return True if transitioning from `current` to `target` is permitted."""
    return target in VALID_SUBMISSION_TRANSITIONS[current]


def assert_valid_transition(current: SubmissionStatus, target: SubmissionStatus) -> None:
    """Raise DomainRuleViolationError if `current -> target` is not an allowed transition."""
    if not is_valid_transition(current, target):
        raise DomainRuleViolationError(
            "invalid_status_transition",
            f"Transition from '{current.value}' to '{target.value}' is not permitted.",
        )


def _validate_monotonic_timestamp(
    timestamp: datetime,
    previous: datetime,
    field_name: str,
) -> None:
    try:
        _require_timezone_aware(timestamp, field_name)
    except ValueError as exc:
        raise DomainRuleViolationError("invalid_timestamp", str(exc)) from exc
    if timestamp < previous:
        raise DomainRuleViolationError(
            "non_monotonic_timestamp",
            f"{field_name} cannot be earlier than the previous submission timestamp.",
        )


def create_student_submission(
    assignment: Assignment,
    *,
    submission_id: str,
    student_id: str,
    document_metadata: SubmissionDocumentMetadata,
    submitted_at: datetime,
    existing_submissions: Iterable[StudentSubmission] = (),
) -> StudentSubmission:
    """Create a validated student submission if the assignment accepts it and no duplicate exists."""
    try:
        _require_timezone_aware(submitted_at, "submitted_at")
    except ValueError as exc:
        raise DomainRuleViolationError("invalid_timestamp", str(exc)) from exc

    if assignment.status != AssignmentStatus.OPEN:
        raise DomainRuleViolationError(
            "assignment_not_open",
            f"Assignment '{assignment.assignment_id}' has status '{assignment.status.value}' "
            "and is not accepting submissions.",
        )

    is_late = False
    if assignment.due_at is not None and submitted_at > assignment.due_at:
        if not assignment.allow_late_submissions:
            raise DomainRuleViolationError(
                "submission_past_deadline",
                f"Submission timestamp exceeds deadline for assignment '{assignment.assignment_id}'.",
            )
        is_late = True

    for existing in existing_submissions:
        if existing.submission_id == submission_id:
            raise DomainRuleViolationError(
                "duplicate_submission_id",
                f"Submission ID '{submission_id}' already exists.",
            )
        if (
            existing.assignment_id == assignment.assignment_id
            and existing.student_id == student_id
        ):
            raise DomainRuleViolationError(
                "duplicate_student_submission",
                f"Student '{student_id}' has already submitted for assignment "
                f"'{assignment.assignment_id}'.",
            )

    return StudentSubmission(
        submission_id=submission_id,
        assignment_id=assignment.assignment_id,
        student_id=student_id,
        submitted_at=submitted_at,
        updated_at=submitted_at,
        document_metadata=document_metadata,
        status=SubmissionStatus.SUBMITTED,
        is_late=is_late,
    )


def start_submission_processing(
    submission: StudentSubmission,
    *,
    updated_at: datetime,
) -> StudentSubmission:
    """Transition a submitted assignment into the automated OCR/evaluation processing state."""
    assert_valid_transition(submission.status, SubmissionStatus.PROCESSING)
    _validate_monotonic_timestamp(updated_at, submission.updated_at, "updated_at")
    return StudentSubmission.model_validate(
        submission.model_copy(
            update={
                "status": SubmissionStatus.PROCESSING,
                "updated_at": updated_at,
            }
        ).model_dump()
    )


def record_workflow_preparation(
    submission: StudentSubmission,
    workflow_result: AssignmentWorkflowResult,
    *,
    updated_at: datetime,
) -> StudentSubmission:
    """Attach provisional workflow output to a processing submission.

    Never transitions a submission to `reviewed` or `released`.
    Failed or ambiguous OCR maps to `needs_manual_transcription` or `evaluation_unavailable`,
    keeping the submission eligible for manual teacher review.
    """
    target_status = _WORKFLOW_TO_SUBMISSION_STATUS[workflow_result.status]
    assert_valid_transition(submission.status, target_status)
    _validate_monotonic_timestamp(updated_at, submission.updated_at, "updated_at")

    if (
        workflow_result.submission_id is not None
        and workflow_result.submission_id != submission.submission_id
    ):
        raise DomainRuleViolationError(
            "submission_id_mismatch",
            f"Workflow result submission_id '{workflow_result.submission_id}' does not match "
            f"submission '{submission.submission_id}'.",
        )

    review_package = workflow_result.review_package
    provisional_summary: ProvisionalEvaluationSummary | None = None
    if review_package is not None:
        provisional_summary = ProvisionalEvaluationSummary(
            workflow_status=workflow_result.status,
            provisional_awarded_marks=review_package.provisional_awarded_marks,
            provisional_confirmed_marks=review_package.provisional_confirmed_marks,
            max_marks=review_package.max_marks,
            review_reasons=list(review_package.review_reasons),
        )

    return StudentSubmission.model_validate(
        submission.model_copy(
            update={
                "status": target_status,
                "updated_at": updated_at,
                "review_package": review_package,
                "provisional_evaluation": provisional_summary,
            }
        ).model_dump()
    )


def begin_teacher_review(
    submission: StudentSubmission,
    *,
    teacher_id: str,
    started_at: datetime,
) -> StudentSubmission:
    """Explicitly begin (or reopen prior to release) a teacher's review of a submission."""
    assert_valid_transition(submission.status, SubmissionStatus.REVIEW_IN_PROGRESS)
    _validate_monotonic_timestamp(started_at, submission.updated_at, "started_at")

    return StudentSubmission.model_validate(
        submission.model_copy(
            update={
                "status": SubmissionStatus.REVIEW_IN_PROGRESS,
                "active_reviewer_id": teacher_id,
                "updated_at": started_at,
            }
        ).model_dump()
    )


def complete_teacher_review(
    submission: StudentSubmission,
    decision: TeacherReviewDecision,
    *,
    updated_at: datetime,
    assignment: Assignment | None = None,
) -> StudentSubmission:
    """Record a teacher's confirmed marks, OCR corrections, and feedback.

    Does not release the result; preserves original document metadata and provisional evidence.
    """
    assert_valid_transition(submission.status, SubmissionStatus.REVIEWED)
    _validate_monotonic_timestamp(updated_at, submission.updated_at, "updated_at")

    if decision.submission_id != submission.submission_id:
        raise DomainRuleViolationError(
            "submission_id_mismatch",
            f"Teacher review submission_id '{decision.submission_id}' does not match "
            f"submission '{submission.submission_id}'.",
        )

    if decision.is_released:
        raise DomainRuleViolationError(
            "premature_release",
            "A teacher review cannot be marked released during review completion; "
            "use release_submission_result after explicit approval.",
        )

    if assignment is not None:
        if assignment.assignment_id != submission.assignment_id:
            raise DomainRuleViolationError(
                "assignment_id_mismatch",
                f"Assignment '{assignment.assignment_id}' does not match submission "
                f"assignment '{submission.assignment_id}'.",
            )
        if abs(decision.max_marks - assignment.total_max_marks) > _MARKS_TOLERANCE:
            raise DomainRuleViolationError(
                "max_marks_mismatch",
                f"Review max_marks ({decision.max_marks}) must equal assignment "
                f"total_max_marks ({assignment.total_max_marks}).",
            )
        expected_questions = {q.question_id: q.max_marks for q in assignment.questions}
        provided_questions = {
            adj.question_id: adj.max_marks for adj in decision.question_adjustments
        }
        if set(expected_questions.keys()) != set(provided_questions.keys()):
            raise DomainRuleViolationError(
                "question_set_mismatch",
                "Teacher review question_adjustments must cover the exact assignment questions.",
            )
        for qid, expected_max in expected_questions.items():
            if abs(provided_questions[qid] - expected_max) > _MARKS_TOLERANCE:
                raise DomainRuleViolationError(
                    "question_max_marks_mismatch",
                    f"Question '{qid}' max_marks ({provided_questions[qid]}) must equal "
                    f"assignment question max_marks ({expected_max}).",
                )

    return StudentSubmission.model_validate(
        submission.model_copy(
            update={
                "status": SubmissionStatus.REVIEWED,
                "active_reviewer_id": decision.teacher_id,
                "teacher_review": decision,
                "updated_at": updated_at,
            }
        ).model_dump()
    )


def approve_teacher_review(
    submission: StudentSubmission,
    *,
    teacher_id: str,
    approved_at: datetime,
) -> StudentSubmission:
    """Explicitly approve a completed teacher review without releasing it yet."""
    if submission.status != SubmissionStatus.REVIEWED or submission.teacher_review is None:
        raise DomainRuleViolationError(
            "review_not_completed",
            "Submission must have a completed teacher review before approval.",
        )

    _validate_monotonic_timestamp(approved_at, submission.updated_at, "approved_at")
    if approved_at < submission.teacher_review.reviewed_at:
        raise DomainRuleViolationError(
            "invalid_approval_timestamp",
            "approved_at cannot be earlier than reviewed_at.",
        )

    if submission.teacher_review.teacher_id != teacher_id:
        raise DomainRuleViolationError(
            "reviewer_mismatch",
            f"Approving teacher '{teacher_id}' does not match reviewing teacher "
            f"'{submission.teacher_review.teacher_id}'.",
        )

    approved_review = TeacherReviewDecision.model_validate(
        submission.teacher_review.model_copy(
            update={
                "is_approved": True,
                "approved_at": approved_at,
            }
        ).model_dump()
    )

    return StudentSubmission.model_validate(
        submission.model_copy(
            update={
                "teacher_review": approved_review,
                "updated_at": approved_at,
            }
        ).model_dump()
    )


def release_submission_result(
    submission: StudentSubmission,
    *,
    teacher_id: str,
    released_at: datetime,
) -> StudentSubmission:
    """Explicitly release an approved teacher review to the student.

    Preserves original document metadata and provisional evaluation evidence untouched.
    """
    assert_valid_transition(submission.status, SubmissionStatus.RELEASED)
    if submission.teacher_review is None:
        raise DomainRuleViolationError(
            "review_missing",
            "Cannot release a submission without a completed teacher review.",
        )
    if not submission.teacher_review.is_approved or submission.teacher_review.approved_at is None:
        raise DomainRuleViolationError(
            "review_not_approved",
            "Teacher review must be explicitly approved before release.",
        )
    if submission.teacher_review.teacher_id != teacher_id:
        raise DomainRuleViolationError(
            "reviewer_mismatch",
            f"Releasing teacher '{teacher_id}' does not match reviewing teacher "
            f"'{submission.teacher_review.teacher_id}'.",
        )

    _validate_monotonic_timestamp(released_at, submission.updated_at, "released_at")
    if released_at < submission.teacher_review.approved_at:
        raise DomainRuleViolationError(
            "invalid_release_timestamp",
            "released_at cannot be earlier than approved_at.",
        )

    released_review = TeacherReviewDecision.model_validate(
        submission.teacher_review.model_copy(
            update={
                "is_released": True,
                "released_at": released_at,
            }
        ).model_dump()
    )

    return StudentSubmission.model_validate(
        submission.model_copy(
            update={
                "status": SubmissionStatus.RELEASED,
                "teacher_review": released_review,
                "updated_at": released_at,
            }
        ).model_dump()
    )


def build_student_result_view(submission: StudentSubmission) -> StudentReleasedResult:
    """Build the student-facing result view, strictly blocking access until teacher release."""
    if (
        submission.status != SubmissionStatus.RELEASED
        or submission.teacher_review is None
        or not submission.teacher_review.is_approved
        or not submission.teacher_review.is_released
        or submission.teacher_review.released_at is None
    ):
        raise DomainRuleViolationError(
            "result_not_released",
            "Student cannot access marks or feedback until the teacher approves and releases the submission.",
        )

    review = submission.teacher_review
    return StudentReleasedResult(
        submission_id=submission.submission_id,
        assignment_id=submission.assignment_id,
        student_id=submission.student_id,
        confirmed_total_marks=review.confirmed_total_marks,
        max_marks=review.max_marks,
        question_results=[
            StudentQuestionResult(
                question_id=adj.question_id,
                confirmed_marks=adj.confirmed_marks,
                max_marks=adj.max_marks,
            )
            for adj in review.question_adjustments
        ],
        teacher_feedback=review.teacher_feedback,
        reviewed_by_teacher_id=review.teacher_id,
        released_at=review.released_at,
    )
