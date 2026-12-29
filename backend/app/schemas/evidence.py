"""Pydantic data contracts for mathematical evidence, recognized steps, and references."""

from enum import Enum

from pydantic import Field, model_validator

from app.schemas.common import ConfidenceScore, IdentifierStr, NyayaBaseSchema


class VerificationStatus(str, Enum):
    """Verification state of a mathematical evidence item."""

    VERIFIED = "verified"
    FAILED = "failed"
    UNVERIFIED = "unverified"
    UNSUPPORTED = "unsupported"
    UNCERTAIN = "uncertain"


class BoundingBox(NyayaBaseSchema):
    """Normalized page-relative bounding box coordinates in [0.0, 1.0]."""

    x: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    y: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    width: float = Field(gt=0.0, le=1.0, allow_inf_nan=False)
    height: float = Field(gt=0.0, le=1.0, allow_inf_nan=False)

    @model_validator(mode="after")
    def _validate_within_page_bounds(self) -> "BoundingBox":
        if self.x + self.width > 1.0 + 1e-9:
            raise ValueError("BoundingBox x + width must not exceed 1.0.")
        if self.y + self.height > 1.0 + 1e-9:
            raise ValueError("BoundingBox y + height must not exceed 1.0.")
        return self


class EvidenceReference(NyayaBaseSchema):
    """Pointer to a specific region or excerpt in a student answer document."""

    reference_id: IdentifierStr
    page_number: int = Field(ge=1, le=500)
    bounding_box: BoundingBox | None = None
    excerpt: str | None = Field(default=None, min_length=1, max_length=1000)


class RecognizedStep(NyayaBaseSchema):
    """Single recognized mathematical step extracted from a student submission."""

    step_id: IdentifierStr
    step_number: int = Field(ge=1, le=200)
    raw_text: str = Field(min_length=1, max_length=4000)
    normalized_expression: str | None = Field(default=None, min_length=1, max_length=4000)
    recognition_confidence: ConfidenceScore | None = None
    reference: EvidenceReference | None = None


class MathematicalEvidence(NyayaBaseSchema):
    """Structured evidence linking recognized steps and reasoning to verification state."""

    evidence_id: IdentifierStr
    criterion_id: IdentifierStr | None = None
    recognized_steps: list[RecognizedStep] = Field(default_factory=list)
    supporting_reasoning: str = Field(min_length=1, max_length=4000)
    references: list[EvidenceReference] = Field(default_factory=list)
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
