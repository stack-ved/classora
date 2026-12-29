"""Pydantic data contracts for mathematical student submissions."""

from datetime import datetime
from enum import Enum

from pydantic import Field, model_validator

from app.schemas.common import IdentifierStr, NyayaBaseSchema


class SubmissionSource(str, Enum):
    """Supported input sources for student mathematical answer submissions."""

    HANDWRITTEN_IMAGE = "handwritten_image"
    HANDWRITTEN_PDF = "handwritten_pdf"
    PRINTED_IMAGE = "printed_image"
    PRINTED_PDF = "printed_pdf"
    TEXT_INPUT = "text_input"


class SubmissionMetadata(NyayaBaseSchema):
    """Non-sensitive contextual metadata associated with a submission."""

    page_number: int | None = Field(default=None, ge=1, le=500)
    total_pages: int | None = Field(default=None, ge=1, le=500)
    submitted_at: datetime | None = None
    language: str = Field(default="en", min_length=2, max_length=16)
    grade_level: int | None = Field(default=None, ge=8, le=10)

    @model_validator(mode="after")
    def _validate_page_bounds(self) -> "SubmissionMetadata":
        if (
            self.page_number is not None
            and self.total_pages is not None
            and self.page_number > self.total_pages
        ):
            raise ValueError("page_number cannot exceed total_pages.")
        return self


class MathSubmission(NyayaBaseSchema):
    """Validated data contract for a student's mathematical answer submission."""

    submission_id: IdentifierStr
    question_id: IdentifierStr
    exam_id: IdentifierStr | None = None
    student_answer: str | None = Field(default=None, max_length=20000)
    source: SubmissionSource
    metadata: SubmissionMetadata = Field(default_factory=SubmissionMetadata)

    @model_validator(mode="after")
    def _validate_source_and_answer(self) -> "MathSubmission":
        if self.student_answer == "":
            raise ValueError(
                "student_answer must be non-empty when provided; use None if not yet transcribed or unreadable."
            )
        if self.source == SubmissionSource.TEXT_INPUT and self.student_answer is None:
            raise ValueError("student_answer is required when source is 'text_input'.")
        return self
