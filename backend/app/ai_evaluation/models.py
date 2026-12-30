"""Strict Pydantic v2 data contracts for Classora's AI Evaluation Engine."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import Field, model_validator

from app.schemas.common import NyayaBaseSchema


class AIEvaluationJobStatus(str, Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"
    TEACHER_REVIEW = "teacher_review"
    APPROVED = "approved"
    PUBLISHED = "published"


class QuestionEvalStatus(str, Enum):
    CORRECT = "correct"
    PARTIALLY_CORRECT = "partially_correct"
    INCORRECT = "incorrect"
    UNANSWERED = "unanswered"
    UNREADABLE = "unreadable"
    NEEDS_REVIEW = "needs_review"


class TeacherReviewStatus(str, Enum):
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    PUBLISHED = "published"


class RubricSource(str, Enum):
    TEACHER_RUBRIC = "teacher_rubric"
    QUESTION_MARKS_AND_INSTRUCTIONS = "question_marks_and_instructions"
    MISSING_CRITERIA_NEEDS_TEACHER_INPUT = "missing_criteria_needs_teacher_input"


class TeacherOCRCorrectionItem(NyayaBaseSchema):
    """Teacher-submitted correction for an OCR-extracted question or student answer."""

    question_id: str = Field(min_length=1, max_length=128)
    corrected_question_text: str | None = Field(default=None, max_length=4000)
    corrected_student_answer: str = Field(default="", max_length=8000)
    corrected_working_steps: list[str] = Field(default_factory=list)
    mark_as_unanswered: bool = False


class AIReevaluationRequest(NyayaBaseSchema):
    """Optional payload when a teacher requests AI re-evaluation (with or without OCR edits)."""

    ocr_corrections: list[TeacherOCRCorrectionItem] = Field(default_factory=list)
    process_immediately: bool = False


class ExtractedAnswerItem(NyayaBaseSchema):
    question_id: str = Field(min_length=1, max_length=128)
    question_number: str = Field(min_length=1, max_length=32)
    page_numbers: list[int] = Field(default_factory=list)
    extracted_answer: str = Field(default="", max_length=8000)
    working_steps: list[str] = Field(default_factory=list)
    is_unanswered: bool = False
    is_unreadable: bool = False
    unreadable_notes: str = Field(default="", max_length=500)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    teacher_corrected: bool = False
    corrected_question_text: str | None = Field(default=None, max_length=4000)


class DocumentExtractionOutput(NyayaBaseSchema):
    page_count: int = Field(ge=1)
    detected_subject: str = Field(default="Mathematics", max_length=64)
    raw_pages_text: list[str] = Field(default_factory=list)
    matched_answers: list[ExtractedAnswerItem] = Field(default_factory=list)
    unmatched_notes: list[str] = Field(default_factory=list)
    has_unreadable_sections: bool = False
    teacher_ocr_corrections: list[dict[str, Any]] = Field(default_factory=list)
    question_evaluation_meta: dict[str, dict[str, Any]] = Field(default_factory=dict)


class MistakeDiagnosis(NyayaBaseSchema):
    """8-part educational mistake breakdown for incorrect or partially correct answers."""

    student_wrote: str = Field(default="", max_length=4000)
    exact_incorrect_step: str = Field(default="", max_length=1000)
    what_is_wrong: str = Field(default="", max_length=1500)
    why_it_is_wrong: str = Field(default="", max_length=1500)
    underlying_concept: str = Field(default="", max_length=256)
    correct_answer: str = Field(default="", max_length=2000)
    step_by_step_solution: list[str] = Field(default_factory=list)
    how_to_avoid_next_time: str = Field(default="", max_length=1000)
    correct_portions: str = Field(default="", max_length=1000)


class QuestionEvaluationOutput(NyayaBaseSchema):
    """Per-question AI evaluation output.

    NOTE on `math_verified`:
    `math_verified=True` means Classora's deterministic SymPy engine completed an
    independent mathematical check (equivalence or step verification). It does NOT
    mean the student's answer is correct — check `status == QuestionEvalStatus.CORRECT`
    for answer correctness.
    """

    question_id: str = Field(min_length=1, max_length=128)
    question_number: str = Field(min_length=1, max_length=32)
    question_text: str = Field(min_length=1, max_length=4000)
    student_answer_text: str = Field(default="", max_length=8000)
    status: QuestionEvalStatus
    suggested_marks: float = Field(ge=0.0)
    max_marks: float = Field(gt=0.0)
    math_verified: bool = Field(
        default=False,
        description="True when SymPy completed a deterministic check (distinct from answer correctness).",
    )
    math_verification_notes: str = Field(default="", max_length=1000)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    mistake_diagnosis: MistakeDiagnosis | None = None
    marking_reasoning: str = Field(default="", max_length=2000)
    recommended_next_step: str = Field(default="", max_length=1000)
    is_uncertain: bool = False
    rubric_source: RubricSource = RubricSource.QUESTION_MARKS_AND_INSTRUCTIONS
    uncertainty_reason: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def _enforce_marks_bounds(self) -> "QuestionEvaluationOutput":
        if self.suggested_marks > self.max_marks:
            raise ValueError(
                f"suggested_marks ({self.suggested_marks}) cannot exceed max_marks ({self.max_marks})."
            )
        return self


class PerformanceOverview(NyayaBaseSchema):
    suggested_marks: float = Field(ge=0.0)
    total_possible_marks: float = Field(ge=0.0)
    percentage: float = Field(ge=0.0, le=100.0)
    correct_count: int = Field(ge=0)
    partially_correct_count: int = Field(ge=0)
    incorrect_count: int = Field(ge=0)
    unanswered_count: int = Field(ge=0)
    needs_review_count: int = Field(ge=0)


class PracticeQuestion(NyayaBaseSchema):
    topic: str = Field(min_length=1, max_length=128)
    question: str = Field(min_length=1, max_length=1500)
    hints: list[str] = Field(default_factory=list)


class ImprovementPlan(NyayaBaseSchema):
    concepts_to_revise: list[str] = Field(default_factory=list)
    recommended_practice_topics: list[str] = Field(default_factory=list)
    practice_questions: list[PracticeQuestion] = Field(default_factory=list)
    suggested_resources: list[str] = Field(default_factory=list)


class PersonalizedFeedbackOutput(NyayaBaseSchema):
    overview: PerformanceOverview
    conceptual_weaknesses: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    improvement_plan: ImprovementPlan = Field(default_factory=ImprovementPlan)


class TeacherQuestionOverride(NyayaBaseSchema):
    question_id: str = Field(min_length=1, max_length=128)
    approved: bool = True
    rejected: bool = False
    final_marks: float = Field(ge=0.0)
    teacher_feedback: str = Field(default="", max_length=4000)
    edited_correct_answer: str | None = Field(default=None, max_length=2000)


class TeacherReviewUpdateRequest(NyayaBaseSchema):
    question_overrides: list[TeacherQuestionOverride] = Field(default_factory=list)
    teacher_comments: str = Field(default="", max_length=4000)
    review_action: str = Field(
        default="save_draft",
        pattern=r"^(save_draft|approve|reject|publish)$",
    )


class AIEvaluationBundle(NyayaBaseSchema):
    """Complete teacher-facing evaluation bundle (separates immutable AI output from teacher edits)."""

    job: dict[str, Any]
    extraction: dict[str, Any] | None = None
    ai_question_evaluations: list[dict[str, Any]] = Field(default_factory=list)
    ai_feedback_report: dict[str, Any] | None = None
    teacher_review: dict[str, Any] | None = None
    audit_logs: list[dict[str, Any]] = Field(default_factory=list)
