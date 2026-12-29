"""Validated domain contracts for assignments, submissions, teacher review, and student results.

Design principles:
- Strictly independent of FastAPI, databases, Supabase, and frontend layers.
- Reuses existing project primitives (`NyayaBaseSchema`, `IdentifierStr`, `MarksValue`,
  `MaxMarksValue`), `MarkingRubric`, `DocumentFormat`, and `TeacherReviewPackage`.
- Never duplicates raw document bytes across domain models.
- Strictly separates AI provisional marks from teacher-confirmed marks, teacher-approved
  results, and student-released results.
"""

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import Field, model_validator

from app.document_processing.models import DocumentFormat
from app.evaluation.assignment_workflow import (
    AssignmentWorkflowStatus,
    TeacherReviewPackage,
)
from app.evaluation.models import MarkingRubric
from app.schemas.common import (
    IdentifierStr,
    MarksValue,
    MaxMarksValue,
    NyayaBaseSchema,
)

_MARKS_TOLERANCE = 1e-4
MAX_ASSIGNMENT_QUESTIONS = 100


class DomainRuleViolationError(ValueError):
    """Structured error raised when a domain or lifecycle invariant is violated."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"[{code}] {message}")


def _require_timezone_aware(dt: datetime, field_name: str) -> None:
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"{field_name} must be a timezone-aware datetime.")


# ---------------------------------------------------------------------------
# Assignment Domain
# ---------------------------------------------------------------------------


class AssignmentStatus(str, Enum):
    """Availability states for a teacher-created assignment."""

    DRAFT = "draft"
    OPEN = "open"
    CLOSED = "closed"
    ARCHIVED = "archived"


class AssignmentQuestion(NyayaBaseSchema):
    """Single question definition within an assignment."""

    question_id: IdentifierStr
    prompt: str = Field(min_length=1, max_length=6000)
    max_marks: MaxMarksValue
    rubric_version_id: IdentifierStr | None = None
    rubric: MarkingRubric | None = None

    @model_validator(mode="after")
    def _validate_question_rubric_consistency(self) -> "AssignmentQuestion":
        if self.rubric is not None:
            if self.rubric.question_id != self.question_id:
                raise ValueError(
                    f"Rubric question_id '{self.rubric.question_id}' does not match "
                    f"question_id '{self.question_id}'."
                )
            if abs(self.rubric.max_marks - self.max_marks) > _MARKS_TOLERANCE:
                raise ValueError(
                    f"Rubric max_marks ({self.rubric.max_marks}) must match "
                    f"question max_marks ({self.max_marks})."
                )
            if self.rubric_version_id is None:
                object.__setattr__(self, "rubric_version_id", self.rubric.rubric_version_id)
            elif self.rubric_version_id != self.rubric.rubric_version_id:
                raise ValueError(
                    f"rubric_version_id '{self.rubric_version_id}' does not match "
                    f"attached rubric version '{self.rubric.rubric_version_id}'."
                )
        return self


class Assignment(NyayaBaseSchema):
    """Teacher-defined assignment with validated questions, marks, class, and academic year."""

    assignment_id: IdentifierStr
    teacher_id: IdentifierStr
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    subject: str = Field(default="Mathematics", min_length=1, max_length=80)
    topic: str = Field(default="", max_length=160)
    assessment_instructions: str = Field(default="", max_length=3000)
    academic_year: str = Field(default="2026-2027", min_length=4, max_length=32)
    questions: list[AssignmentQuestion] = Field(
        min_length=1,
        max_length=MAX_ASSIGNMENT_QUESTIONS,
    )
    total_max_marks: MaxMarksValue
    rubric_version_id: IdentifierStr | None = None
    classroom_id: IdentifierStr | None = None
    created_at: datetime
    published_at: datetime | None = None
    due_at: datetime | None = None
    due_timezone: str = Field(default="Asia/Kathmandu", min_length=1, max_length=64)
    allow_late_submissions: bool = False
    allow_resubmission: bool = False
    status: AssignmentStatus = AssignmentStatus.DRAFT

    @model_validator(mode="after")
    def _validate_assignment_integrity(self) -> "Assignment":
        _require_timezone_aware(self.created_at, "created_at")
        if self.published_at is not None:
            _require_timezone_aware(self.published_at, "published_at")
        if self.due_at is not None:
            _require_timezone_aware(self.due_at, "due_at")
            if self.due_at <= self.created_at:
                raise ValueError("due_at must be strictly after created_at.")

        seen_question_ids: set[str] = set()
        summed_marks = 0.0
        for question in self.questions:
            if question.question_id in seen_question_ids:
                raise ValueError(
                    f"Duplicate question_id '{question.question_id}' in assignment."
                )
            seen_question_ids.add(question.question_id)
            summed_marks += question.max_marks

        if abs(summed_marks - self.total_max_marks) > _MARKS_TOLERANCE:
            raise ValueError(
                f"Sum of question max_marks ({summed_marks}) must equal "
                f"total_max_marks ({self.total_max_marks})."
            )
        return self

    def can_accept_submission(self, at: datetime) -> bool:
        """Return True iff the assignment is open and accepts submissions at `at`."""
        _require_timezone_aware(at, "at")
        if self.status != AssignmentStatus.OPEN:
            return False
        if self.due_at is not None and at > self.due_at and not self.allow_late_submissions:
            return False
        return True

    def get_question(self, question_id: str) -> AssignmentQuestion | None:
        """Look up a question by its identifier."""
        for question in self.questions:
            if question.question_id == question_id:
                return question
        return None


# ---------------------------------------------------------------------------
# Student Submission Domain
# ---------------------------------------------------------------------------


class SubmissionStatus(str, Enum):
    """Explicit lifecycle states for a student assignment submission."""

    SUBMITTED = "submitted"
    PROCESSING = "processing"
    READY_FOR_TEACHER_REVIEW = "ready_for_teacher_review"
    NEEDS_MANUAL_TRANSCRIPTION = "needs_manual_transcription"
    EVALUATION_UNAVAILABLE = "evaluation_unavailable"
    REVIEW_IN_PROGRESS = "review_in_progress"
    REVIEWED = "reviewed"
    RELEASED = "released"


class SubmissionDocumentMetadata(NyayaBaseSchema):
    """Lightweight metadata for an uploaded student document (no raw byte duplication)."""

    filename: str = Field(min_length=1, max_length=255)
    source_format: DocumentFormat
    mime_type: str = Field(min_length=1, max_length=100)
    file_size_bytes: int = Field(ge=1)
    page_count: int = Field(ge=1)
    document_sha256: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{64}$")

    @model_validator(mode="after")
    def _validate_filename(self) -> "SubmissionDocumentMetadata":
        if "/" in self.filename or "\\" in self.filename or ".." in self.filename:
            raise ValueError("filename must be a safe basename without path separators.")
        return self


class ProvisionalEvaluationSummary(NyayaBaseSchema):
    """Provisional AI-assisted evaluation summary, strictly distinct from teacher marks."""

    workflow_status: AssignmentWorkflowStatus
    provisional_awarded_marks: MarksValue | None = None
    provisional_confirmed_marks: MarksValue = 0.0
    max_marks: MaxMarksValue
    review_reasons: list[str] = Field(default_factory=list)
    is_provisional: Literal[True] = True
    requires_teacher_review: Literal[True] = True
    is_teacher_approved: Literal[False] = False
    is_published: Literal[False] = False

    @model_validator(mode="after")
    def _validate_provisional_marks(self) -> "ProvisionalEvaluationSummary":
        if (
            self.provisional_awarded_marks is not None
            and self.provisional_awarded_marks > self.max_marks + _MARKS_TOLERANCE
        ):
            raise ValueError(
                f"provisional_awarded_marks ({self.provisional_awarded_marks}) "
                f"cannot exceed max_marks ({self.max_marks})."
            )
        if self.provisional_confirmed_marks > self.max_marks + _MARKS_TOLERANCE:
            raise ValueError(
                f"provisional_confirmed_marks ({self.provisional_confirmed_marks}) "
                f"cannot exceed max_marks ({self.max_marks})."
            )
        return self


# ---------------------------------------------------------------------------
# Teacher Review & Student Result Domain
# ---------------------------------------------------------------------------


class OCRCorrection(NyayaBaseSchema):
    """Traceable teacher correction to an OCR-recognized text block or page excerpt."""

    page_index: int = Field(ge=0)
    page_number: int = Field(ge=1)
    block_reading_order: int | None = Field(default=None, ge=0)
    original_ocr_text: str = Field(max_length=1000)
    corrected_text: str = Field(min_length=1, max_length=1000)
    note: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def _validate_page_numbering(self) -> "OCRCorrection":
        if self.page_number != self.page_index + 1:
            raise ValueError(
                f"page_number ({self.page_number}) must equal page_index + 1 ({self.page_index + 1})."
            )
        return self


class QuestionMarkAdjustment(NyayaBaseSchema):
    """Question-level teacher mark confirmation or override."""

    question_id: IdentifierStr
    max_marks: MaxMarksValue
    provisional_marks: MarksValue | None = None
    confirmed_marks: MarksValue
    adjustment_reason: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def _validate_marks(self) -> "QuestionMarkAdjustment":
        if self.confirmed_marks > self.max_marks + _MARKS_TOLERANCE:
            raise ValueError(
                f"confirmed_marks ({self.confirmed_marks}) cannot exceed "
                f"max_marks ({self.max_marks}) for question '{self.question_id}'."
            )
        if (
            self.provisional_marks is not None
            and self.provisional_marks > self.max_marks + _MARKS_TOLERANCE
        ):
            raise ValueError(
                f"provisional_marks ({self.provisional_marks}) cannot exceed "
                f"max_marks ({self.max_marks}) for question '{self.question_id}'."
            )
        return self


class TeacherReviewDecision(NyayaBaseSchema):
    """Authoritative teacher review record separating confirmation, approval, and release."""

    review_id: IdentifierStr
    submission_id: IdentifierStr
    teacher_id: IdentifierStr
    ocr_corrections: list[OCRCorrection] = Field(default_factory=list)
    question_adjustments: list[QuestionMarkAdjustment] = Field(
        min_length=1,
        max_length=MAX_ASSIGNMENT_QUESTIONS,
    )
    confirmed_total_marks: MarksValue
    max_marks: MaxMarksValue
    teacher_feedback: str = Field(min_length=1, max_length=4000)
    reviewed_at: datetime
    is_approved: bool = False
    approved_at: datetime | None = None
    is_released: bool = False
    released_at: datetime | None = None

    @model_validator(mode="after")
    def _validate_review_invariants(self) -> "TeacherReviewDecision":
        _require_timezone_aware(self.reviewed_at, "reviewed_at")

        seen_qids: set[str] = set()
        summed_max = 0.0
        summed_confirmed = 0.0
        for adj in self.question_adjustments:
            if adj.question_id in seen_qids:
                raise ValueError(
                    f"Duplicate question_id '{adj.question_id}' in question_adjustments."
                )
            seen_qids.add(adj.question_id)
            summed_max += adj.max_marks
            summed_confirmed += adj.confirmed_marks

        if abs(summed_max - self.max_marks) > _MARKS_TOLERANCE:
            raise ValueError(
                f"Sum of question adjustment max_marks ({summed_max}) must equal "
                f"review max_marks ({self.max_marks})."
            )
        if abs(summed_confirmed - self.confirmed_total_marks) > _MARKS_TOLERANCE:
            raise ValueError(
                f"Sum of question confirmed_marks ({summed_confirmed}) must equal "
                f"confirmed_total_marks ({self.confirmed_total_marks})."
            )
        if self.confirmed_total_marks > self.max_marks + _MARKS_TOLERANCE:
            raise ValueError(
                f"confirmed_total_marks ({self.confirmed_total_marks}) cannot exceed "
                f"max_marks ({self.max_marks})."
            )

        if self.is_approved:
            if self.approved_at is None:
                raise ValueError("approved_at is required when is_approved is True.")
            _require_timezone_aware(self.approved_at, "approved_at")
            if self.approved_at < self.reviewed_at:
                raise ValueError("approved_at cannot be earlier than reviewed_at.")
        else:
            if self.approved_at is not None:
                raise ValueError("approved_at must be None when is_approved is False.")

        if self.is_released:
            if not self.is_approved or self.approved_at is None:
                raise ValueError(
                    "Review must be explicitly approved before it can be released."
                )
            if self.released_at is None:
                raise ValueError("released_at is required when is_released is True.")
            _require_timezone_aware(self.released_at, "released_at")
            if self.released_at < self.approved_at:
                raise ValueError("released_at cannot be earlier than approved_at.")
        else:
            if self.released_at is not None:
                raise ValueError("released_at must be None when is_released is False.")

        return self


class StudentSubmission(NyayaBaseSchema):
    """Student submission linking original document metadata, provisional review, and teacher decision."""

    submission_id: IdentifierStr
    assignment_id: IdentifierStr
    student_id: IdentifierStr
    submitted_at: datetime
    updated_at: datetime
    document_metadata: SubmissionDocumentMetadata
    status: SubmissionStatus = SubmissionStatus.SUBMITTED
    is_late: bool = False
    classroom_id: IdentifierStr | None = None
    academic_year: str = Field(default="2026-2027", min_length=4, max_length=32)
    version_number: int = Field(default=1, ge=1)
    previous_versions: list[dict[str, object]] = Field(default_factory=list)
    review_package: TeacherReviewPackage | None = None
    provisional_evaluation: ProvisionalEvaluationSummary | None = None
    active_reviewer_id: IdentifierStr | None = None
    teacher_review: TeacherReviewDecision | None = None

    @model_validator(mode="after")
    def _validate_submission_invariants(self) -> "StudentSubmission":
        _require_timezone_aware(self.submitted_at, "submitted_at")
        _require_timezone_aware(self.updated_at, "updated_at")
        if self.updated_at < self.submitted_at:
            raise ValueError("updated_at cannot be earlier than submitted_at.")

        if (
            self.review_package is not None
            and self.review_package.submission_id is not None
            and self.review_package.submission_id != self.submission_id
        ):
            raise ValueError(
                f"review_package.submission_id '{self.review_package.submission_id}' "
                f"must match submission_id '{self.submission_id}'."
            )

        if (
            self.teacher_review is not None
            and self.teacher_review.submission_id != self.submission_id
        ):
            raise ValueError(
                f"teacher_review.submission_id '{self.teacher_review.submission_id}' "
                f"must match submission_id '{self.submission_id}'."
            )

        if self.status == SubmissionStatus.REVIEWED:
            if self.teacher_review is None:
                raise ValueError(
                    "teacher_review is required when submission status is 'reviewed'."
                )
            if self.teacher_review.is_released:
                raise ValueError(
                    "Submission with a released teacher_review must have status 'released'."
                )
        elif self.status == SubmissionStatus.RELEASED:
            if self.teacher_review is None:
                raise ValueError(
                    "teacher_review is required when submission status is 'released'."
                )
            if not self.teacher_review.is_approved or not self.teacher_review.is_released:
                raise ValueError(
                    "teacher_review must be approved and released when submission status is 'released'."
                )
        elif self.status == SubmissionStatus.REVIEW_IN_PROGRESS:
            if self.teacher_review is not None and self.teacher_review.is_released:
                raise ValueError(
                    "A released teacher_review cannot revert to 'review_in_progress'."
                )
        else:
            if self.teacher_review is not None:
                raise ValueError(
                    f"teacher_review must be None when submission status is '{self.status.value}'."
                )

        return self


class StudentQuestionResult(NyayaBaseSchema):
    """Student-visible confirmed score for a single question."""

    question_id: IdentifierStr
    confirmed_marks: MarksValue
    max_marks: MaxMarksValue

    @model_validator(mode="after")
    def _validate_marks(self) -> "StudentQuestionResult":
        if self.confirmed_marks > self.max_marks + _MARKS_TOLERANCE:
            raise ValueError(
                f"confirmed_marks ({self.confirmed_marks}) cannot exceed "
                f"max_marks ({self.max_marks})."
            )
        return self


class StudentReleasedResult(NyayaBaseSchema):
    """Student-facing result view, constructible ONLY after explicit teacher release."""

    submission_id: IdentifierStr
    assignment_id: IdentifierStr
    student_id: IdentifierStr
    confirmed_total_marks: MarksValue
    max_marks: MaxMarksValue
    question_results: list[StudentQuestionResult] = Field(
        min_length=1,
        max_length=MAX_ASSIGNMENT_QUESTIONS,
    )
    teacher_feedback: str = Field(min_length=1, max_length=4000)
    reviewed_by_teacher_id: IdentifierStr
    released_at: datetime
    is_teacher_approved: Literal[True] = True
    is_released: Literal[True] = True

    @model_validator(mode="after")
    def _validate_student_result(self) -> "StudentReleasedResult":
        _require_timezone_aware(self.released_at, "released_at")
        summed_max = sum(q.max_marks for q in self.question_results)
        summed_confirmed = sum(q.confirmed_marks for q in self.question_results)
        if abs(summed_max - self.max_marks) > _MARKS_TOLERANCE:
            raise ValueError(
                f"Sum of question max_marks ({summed_max}) must equal max_marks ({self.max_marks})."
            )
        if abs(summed_confirmed - self.confirmed_total_marks) > _MARKS_TOLERANCE:
            raise ValueError(
                f"Sum of question confirmed_marks ({summed_confirmed}) must equal "
                f"confirmed_total_marks ({self.confirmed_total_marks})."
            )
        return self
