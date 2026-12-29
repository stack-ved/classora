"""Pydantic data contracts for rubric-governed evaluation results.

Enforces the No Silent Zero principle at the data-contract level:
- Unreadable, unsupported, and pending evaluations cannot silently receive marks (including 0.0).
- Legitimate zero marks are only valid when status is explicitly 'evaluated'.
- Unreadable, unsupported, and needs_review evaluations must request human review.
"""

from enum import Enum

from pydantic import Field, model_validator

from app.schemas.common import (
    ConfidenceScore,
    IdentifierStr,
    MarksValue,
    MaxMarksValue,
    NyayaBaseSchema,
)
from app.schemas.evidence import MathematicalEvidence


class EvaluationStatus(str, Enum):
    """Explicit lifecycle and certainty states for an evaluation result."""

    EVALUATED = "evaluated"
    NEEDS_REVIEW = "needs_review"
    UNREADABLE = "unreadable"
    UNSUPPORTED_MATH = "unsupported_math"
    PENDING = "pending"


class ReviewReason(str, Enum):
    """Standardized reasons for flagging a submission for teacher review."""

    UNREADABLE_HANDWRITING = "unreadable_handwriting"
    LOW_CONFIDENCE = "low_confidence"
    ALTERNATIVE_METHOD = "alternative_method"
    UNSUPPORTED_MATHEMATICS = "unsupported_mathematics"
    INSUFFICIENT_VISIBLE_WORKING = "insufficient_visible_working"
    OTHER = "other"


class ConfidenceInfo(NyayaBaseSchema):
    """Confidence metrics recorded for an evaluation without hardcoding thresholds."""

    overall: ConfidenceScore | None = None
    recognition: ConfidenceScore | None = None
    verification: ConfidenceScore | None = None
    notes: str | None = Field(default=None, min_length=1, max_length=1000)


class EvaluationResult(NyayaBaseSchema):
    """Structured provisional evaluation contract linked to a locked rubric version."""

    submission_id: IdentifierStr
    question_id: IdentifierStr
    rubric_version_id: IdentifierStr
    status: EvaluationStatus
    awarded_marks: MarksValue | None = None
    max_marks: MaxMarksValue
    is_provisional: bool = True
    confidence: ConfidenceInfo = Field(default_factory=ConfidenceInfo)
    requires_human_review: bool = False
    review_reasons: list[ReviewReason] = Field(default_factory=list)
    explanation: str = Field(min_length=1, max_length=4000)
    evidence: list[MathematicalEvidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_evaluation_integrity(self) -> "EvaluationResult":
        if self.awarded_marks is not None and self.awarded_marks > self.max_marks:
            raise ValueError("awarded_marks cannot exceed max_marks.")

        # No Silent Zero: unreadable and unsupported submissions must never carry marks
        # and must always be flagged for human teacher review.
        if self.status in (
            EvaluationStatus.UNREADABLE,
            EvaluationStatus.UNSUPPORTED_MATH,
        ):
            if self.awarded_marks is not None:
                raise ValueError(
                    f"awarded_marks must be None when status is '{self.status.value}' "
                    "(No Silent Zero principle)."
                )
            if not self.requires_human_review:
                raise ValueError(
                    f"requires_human_review must be True when status is '{self.status.value}'."
                )

        # Pending evaluations have not occurred yet and must not carry marks.
        if self.status == EvaluationStatus.PENDING and self.awarded_marks is not None:
            raise ValueError("awarded_marks must be None when status is 'pending'.")

        # Completed evaluations must explicitly record awarded marks (0.0 allowed when valid).
        if self.status == EvaluationStatus.EVALUATED and self.awarded_marks is None:
            raise ValueError("awarded_marks is required when status is 'evaluated'.")

        # Needs-review status and explicit review reasons must align with requires_human_review.
        if self.status == EvaluationStatus.NEEDS_REVIEW and not self.requires_human_review:
            raise ValueError(
                "requires_human_review must be True when status is 'needs_review'."
            )
        if self.review_reasons and not self.requires_human_review:
            raise ValueError(
                "requires_human_review must be True when review_reasons are provided."
            )

        return self
