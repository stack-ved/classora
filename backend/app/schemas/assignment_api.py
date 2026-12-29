"""API request and response schemas for assignments, submissions, teacher review, and results.

Kept strictly separate from `app/domain/models.py` so HTTP contracts never leak raw
document bytes, internal filesystem paths, secrets, or unreleased teacher/provisional data
to students.
"""

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.document_processing.models import DocumentFormat
from app.document_processing.question_classifier import (
    ClassifiedContentBlock,
    DocumentContextSummary,
)
from app.document_processing.question_extractor import (
    ExtractedAssignmentQuestion,
    PDFQuestionExtractionStatus,
)
from app.domain import (
    Assignment,
    AssignmentQuestion,
    AssignmentStatus,
    OCRCorrection,
    ProvisionalEvaluationSummary,
    QuestionMarkAdjustment,
    StudentReleasedResult,
    StudentSubmission,
    SubmissionDocumentMetadata,
    SubmissionStatus,
    TeacherReviewDecision,
)
from app.evaluation.assignment_workflow import AssignmentWorkflowStatus
from app.evaluation.models import MarkingRubric
from app.evaluation.workbench_evidence import (
    PersonalizedFeedbackDraft,
    SubmissionAnalysisEvidence,
)
from app.schemas.common import (
    IdentifierStr,
    MarksValue,
    MaxMarksValue,
    NyayaBaseSchema,
)

PROTOTYPE_DOCUMENT_STORAGE_NOTE = (
    "Original uploaded document bytes are persisted in local server-controlled storage "
    "outside publicly served directories; only metadata and opaque references are stored in SQLite."
)


# ---------------------------------------------------------------------------
# Assignment API Schemas
# ---------------------------------------------------------------------------


class AssignmentQuestionCreateRequest(NyayaBaseSchema):
    """Question definition submitted by a teacher when creating an assignment."""

    question_id: IdentifierStr
    prompt: str = Field(min_length=1, max_length=6000)
    max_marks: MaxMarksValue
    rubric_version_id: IdentifierStr | None = None
    rubric: MarkingRubric | None = None


class AssignmentCreateRequest(NyayaBaseSchema):
    """Teacher request payload to create a new classroom-scoped assignment."""

    assignment_id: IdentifierStr | None = None
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    subject: str = Field(default="Mathematics", min_length=1, max_length=80)
    topic: str = Field(default="", max_length=160)
    assessment_instructions: str = Field(default="", max_length=3000)
    academic_year: str = Field(default="2026-2027", min_length=4, max_length=32)
    questions: list[AssignmentQuestionCreateRequest] = Field(min_length=1, max_length=100)
    total_max_marks: MaxMarksValue
    rubric_version_id: IdentifierStr | None = None
    classroom_id: IdentifierStr
    published_at: datetime | None = None
    due_at: datetime | None = None
    due_timezone: str = Field(default="Asia/Kathmandu", min_length=1, max_length=64)
    allow_late_submissions: bool = False
    allow_resubmission: bool = False
    status: AssignmentStatus = AssignmentStatus.DRAFT
    source_document_ref: str | None = Field(default=None, max_length=64)
    teacher_confirmed_extraction: bool = False


class AssignmentPDFExtractionResponse(NyayaBaseSchema):
    """Teacher-only response after uploading a PDF for question extraction."""

    status: PDFQuestionExtractionStatus
    filename: str
    file_size_bytes: int = Field(ge=0)
    page_count: int = Field(ge=0)
    source_document_ref: str
    questions: list[ExtractedAssignmentQuestion]
    classified_blocks: list[ClassifiedContentBlock] = Field(default_factory=list)
    document_context: DocumentContextSummary = Field(
        default_factory=DocumentContextSummary
    )
    classifier_used: Literal["gemini_semantic", "conservative_fallback"] = (
        "conservative_fallback"
    )
    warnings: list[str]
    used_ocr_pages: list[int]
    manual_fallback_required: bool
    requires_teacher_confirmation: Literal[True] = True
    is_published: Literal[False] = False
    message: str


class AssignmentStatusUpdateRequest(NyayaBaseSchema):
    """Teacher request payload to update assignment availability status."""

    status: AssignmentStatus


class AssignmentQuestionResponse(NyayaBaseSchema):
    """Public question representation within an assignment response."""

    question_id: IdentifierStr
    prompt: str
    max_marks: MaxMarksValue
    rubric_version_id: IdentifierStr | None = None
    has_rubric: bool = False


class AssignmentResponse(NyayaBaseSchema):
    """API representation of an Assignment."""

    assignment_id: IdentifierStr
    teacher_id: IdentifierStr
    title: str
    description: str
    subject: str = "Mathematics"
    topic: str = ""
    assessment_instructions: str = ""
    academic_year: str = "2026-2027"
    questions: list[AssignmentQuestionResponse]
    total_max_marks: MaxMarksValue
    rubric_version_id: IdentifierStr | None = None
    classroom_id: IdentifierStr | None = None
    created_at: datetime
    published_at: datetime | None = None
    due_at: datetime | None = None
    due_timezone: str = "Asia/Kathmandu"
    allow_late_submissions: bool = False
    allow_resubmission: bool = False
    has_source_document: bool = False
    status: AssignmentStatus
    student_state: Literal["upcoming", "open", "submitted", "overdue", "closed"] | None = None

    @classmethod
    def from_domain(
        cls,
        assignment: Assignment,
        *,
        has_source_document: bool = False,
        student_state: Literal["upcoming", "open", "submitted", "overdue", "closed"] | None = None,
    ) -> "AssignmentResponse":
        return cls(
            assignment_id=assignment.assignment_id,
            teacher_id=assignment.teacher_id,
            title=assignment.title,
            description=assignment.description,
            subject=assignment.subject,
            topic=assignment.topic,
            assessment_instructions=assignment.assessment_instructions,
            academic_year=assignment.academic_year,
            questions=[
                AssignmentQuestionResponse(
                    question_id=q.question_id,
                    prompt=q.prompt,
                    max_marks=q.max_marks,
                    rubric_version_id=q.rubric_version_id,
                    has_rubric=q.rubric is not None,
                )
                for q in assignment.questions
            ],
            total_max_marks=assignment.total_max_marks,
            rubric_version_id=assignment.rubric_version_id,
            classroom_id=assignment.classroom_id,
            created_at=assignment.created_at,
            published_at=assignment.published_at,
            due_at=assignment.due_at,
            due_timezone=assignment.due_timezone,
            allow_late_submissions=assignment.allow_late_submissions,
            allow_resubmission=assignment.allow_resubmission,
            has_source_document=has_source_document,
            status=assignment.status,
            student_state=student_state,
        )


class AssignmentListResponse(NyayaBaseSchema):
    """List envelope for assignment queries."""

    items: list[AssignmentResponse]
    total: int = Field(ge=0)


# ---------------------------------------------------------------------------
# Submission & Review API Schemas
# ---------------------------------------------------------------------------


class DocumentMetadataResponse(NyayaBaseSchema):
    """Safe document metadata response (never contains raw bytes or host paths)."""

    filename: str
    source_format: DocumentFormat
    mime_type: str
    file_size_bytes: int = Field(ge=1)
    page_count: int = Field(ge=1)
    document_sha256: str | None = None

    @classmethod
    def from_domain(
        cls, metadata: SubmissionDocumentMetadata
    ) -> "DocumentMetadataResponse":
        return cls(
            filename=metadata.filename,
            source_format=metadata.source_format,
            mime_type=metadata.mime_type,
            file_size_bytes=metadata.file_size_bytes,
            page_count=metadata.page_count,
            document_sha256=metadata.document_sha256,
        )


class ProvisionalEvaluationResponse(NyayaBaseSchema):
    """Teacher-only provisional AI evaluation summary."""

    workflow_status: AssignmentWorkflowStatus
    provisional_awarded_marks: MarksValue | None = None
    provisional_confirmed_marks: MarksValue
    max_marks: MaxMarksValue
    review_reasons: list[str]
    is_provisional: Literal[True] = True
    requires_teacher_review: Literal[True] = True
    is_teacher_approved: Literal[False] = False
    is_published: Literal[False] = False

    @classmethod
    def from_domain(
        cls, summary: ProvisionalEvaluationSummary
    ) -> "ProvisionalEvaluationResponse":
        return cls(
            workflow_status=summary.workflow_status,
            provisional_awarded_marks=summary.provisional_awarded_marks,
            provisional_confirmed_marks=summary.provisional_confirmed_marks,
            max_marks=summary.max_marks,
            review_reasons=list(summary.review_reasons),
        )


class TeacherReviewSubmitRequest(NyayaBaseSchema):
    """Teacher request payload to submit OCR corrections, confirmed marks, and feedback.

    Intentionally excludes `is_approved` and `is_released` so approval and release remain
    explicit separate actions.
    """

    review_id: IdentifierStr | None = None
    ocr_corrections: list[OCRCorrection] = Field(default_factory=list)
    question_adjustments: list[QuestionMarkAdjustment] = Field(min_length=1, max_length=50)
    confirmed_total_marks: MarksValue
    max_marks: MaxMarksValue
    teacher_feedback: str = Field(min_length=1, max_length=4000)
    structured_feedback: PersonalizedFeedbackDraft | None = None


class TeacherReviewResponse(NyayaBaseSchema):
    """Teacher-visible representation of a completed review decision."""

    review_id: IdentifierStr
    submission_id: IdentifierStr
    teacher_id: IdentifierStr
    ocr_corrections: list[OCRCorrection]
    question_adjustments: list[QuestionMarkAdjustment]
    confirmed_total_marks: MarksValue
    max_marks: MaxMarksValue
    teacher_feedback: str
    reviewed_at: datetime
    is_approved: bool
    approved_at: datetime | None = None
    is_released: bool
    released_at: datetime | None = None

    @classmethod
    def from_domain(cls, decision: TeacherReviewDecision) -> "TeacherReviewResponse":
        return cls(
            review_id=decision.review_id,
            submission_id=decision.submission_id,
            teacher_id=decision.teacher_id,
            ocr_corrections=list(decision.ocr_corrections),
            question_adjustments=list(decision.question_adjustments),
            confirmed_total_marks=decision.confirmed_total_marks,
            max_marks=decision.max_marks,
            teacher_feedback=decision.teacher_feedback,
            reviewed_at=decision.reviewed_at,
            is_approved=decision.is_approved,
            approved_at=decision.approved_at,
            is_released=decision.is_released,
            released_at=decision.released_at,
        )


class SubmissionTeacherResponse(NyayaBaseSchema):
    """Teacher-facing submission view including provisional evaluation and review state."""

    submission_id: IdentifierStr
    assignment_id: IdentifierStr
    student_id: IdentifierStr
    submitted_at: datetime
    updated_at: datetime
    status: SubmissionStatus
    is_late: bool = False
    classroom_id: IdentifierStr | None = None
    academic_year: str = "2026-2027"
    version_number: int = 1
    previous_versions_count: int = 0
    document_metadata: DocumentMetadataResponse
    provisional_evaluation: ProvisionalEvaluationResponse | None = None
    active_reviewer_id: IdentifierStr | None = None
    teacher_review: TeacherReviewResponse | None = None

    @classmethod
    def from_domain(cls, submission: StudentSubmission) -> "SubmissionTeacherResponse":
        return cls(
            submission_id=submission.submission_id,
            assignment_id=submission.assignment_id,
            student_id=submission.student_id,
            submitted_at=submission.submitted_at,
            updated_at=submission.updated_at,
            status=submission.status,
            is_late=submission.is_late,
            classroom_id=submission.classroom_id,
            academic_year=submission.academic_year,
            version_number=submission.version_number,
            previous_versions_count=len(submission.previous_versions),
            document_metadata=DocumentMetadataResponse.from_domain(
                submission.document_metadata
            ),
            provisional_evaluation=(
                ProvisionalEvaluationResponse.from_domain(
                    submission.provisional_evaluation
                )
                if submission.provisional_evaluation is not None
                else None
            ),
            active_reviewer_id=submission.active_reviewer_id,
            teacher_review=(
                TeacherReviewResponse.from_domain(submission.teacher_review)
                if submission.teacher_review is not None
                else None
            ),
        )


class SubmissionStudentResponse(NyayaBaseSchema):
    """Student-facing submission view strictly excluding provisional marks & unreleased feedback."""

    submission_id: IdentifierStr
    assignment_id: IdentifierStr
    student_id: IdentifierStr
    submitted_at: datetime
    updated_at: datetime
    status: SubmissionStatus
    is_late: bool = False
    document_metadata: DocumentMetadataResponse
    is_released: bool

    @classmethod
    def from_domain(cls, submission: StudentSubmission) -> "SubmissionStudentResponse":
        return cls(
            submission_id=submission.submission_id,
            assignment_id=submission.assignment_id,
            student_id=submission.student_id,
            submitted_at=submission.submitted_at,
            updated_at=submission.updated_at,
            status=submission.status,
            is_late=submission.is_late,
            document_metadata=DocumentMetadataResponse.from_domain(
                submission.document_metadata
            ),
            is_released=submission.status == SubmissionStatus.RELEASED,
        )


class SubmissionUploadResponse(NyayaBaseSchema):
    """Response returned to a student after uploading an assignment document."""

    submission: SubmissionStudentResponse
    warnings: list[str] = Field(default_factory=list)
    storage_limitation_note: str = PROTOTYPE_DOCUMENT_STORAGE_NOTE


class TeacherSubmissionListResponse(NyayaBaseSchema):
    """List envelope for teacher submission queries and review queues."""

    items: list[SubmissionTeacherResponse]
    total: int = Field(ge=0)


class StudentSubmissionListResponse(NyayaBaseSchema):
    """List envelope for student submission queries."""

    items: list[SubmissionStudentResponse]
    total: int = Field(ge=0)


class TeacherReviewPackageResponse(NyayaBaseSchema):
    """Teacher review package response combining assignment context and submission evidence."""

    assignment: AssignmentResponse
    submission: SubmissionTeacherResponse
    student_name: str | None = None
    student_code: str | None = None
    classroom_name: str | None = None
    analysis_evidence: SubmissionAnalysisEvidence | None = None
    structured_feedback: PersonalizedFeedbackDraft | None = None
    original_document_stored: bool = True
    storage_limitation_note: str = PROTOTYPE_DOCUMENT_STORAGE_NOTE


# ---------------------------------------------------------------------------
# Student Result API Schemas
# ---------------------------------------------------------------------------


class StudentQuestionScoreResponse(NyayaBaseSchema):
    """Student-visible confirmed score for a single question."""

    question_id: IdentifierStr
    confirmed_marks: MarksValue
    max_marks: MaxMarksValue


class StudentResultResponse(NyayaBaseSchema):
    """Student-facing released result strictly exposing only teacher-confirmed data."""

    submission_id: IdentifierStr
    assignment_id: IdentifierStr
    student_id: IdentifierStr
    confirmed_total_marks: MarksValue
    max_marks: MaxMarksValue
    question_results: list[StudentQuestionScoreResponse]
    teacher_feedback: str
    reviewed_by_teacher_id: IdentifierStr
    released_at: datetime
    is_teacher_approved: Literal[True] = True
    is_released: Literal[True] = True

    @classmethod
    def from_domain(cls, result: StudentReleasedResult) -> "StudentResultResponse":
        return cls(
            submission_id=result.submission_id,
            assignment_id=result.assignment_id,
            student_id=result.student_id,
            confirmed_total_marks=result.confirmed_total_marks,
            max_marks=result.max_marks,
            question_results=[
                StudentQuestionScoreResponse(
                    question_id=q.question_id,
                    confirmed_marks=q.confirmed_marks,
                    max_marks=q.max_marks,
                )
                for q in result.question_results
            ],
            teacher_feedback=result.teacher_feedback,
            reviewed_by_teacher_id=result.reviewed_by_teacher_id,
            released_at=result.released_at,
        )


class StudentResultListResponse(NyayaBaseSchema):
    """List envelope for student released results."""

    items: list[StudentResultResponse]
    total: int = Field(ge=0)


class TeacherReleaseResponse(NyayaBaseSchema):
    """Response returned to the teacher upon explicitly releasing an approved result."""

    submission: SubmissionTeacherResponse
    released_result: StudentResultResponse
