"""Strict Pydantic data contracts for OCR and handwriting recognition.

Design principles:
- OCR recognition confidence is strictly separate from Phase 2 mathematical verification confidence.
- Optional fields (bounding boxes, confidence) remain None when unavailable; never fabricated.
- Low recognition confidence, empty recognition, warnings, and failures require teacher review.
- Mock provider outputs are explicitly marked (`is_mock=True`) and never presented as real OCR.
"""

from enum import Enum

from pydantic import Field, model_validator

from app.document_processing.models import OCRReadyDocument, PreferredOCRVariant
from app.schemas.common import ConfidenceScore, IdentifierStr, NyayaBaseSchema
from app.schemas.evidence import BoundingBox

MAX_OCR_PAGES = 20
MAX_BLOCKS_PER_PAGE = 500
MAX_BLOCK_TEXT_LEN = 4000
MAX_PAGE_TEXT_LEN = 20000
DEFAULT_LOW_CONFIDENCE_THRESHOLD = 0.70

_FORBIDDEN_METADATA_SUBSTRINGS: tuple[str, ...] = (
    "api_key",
    "secret",
    "token",
    "password",
    "authorization",
)


class OCRStatus(str, Enum):
    """Explicit outcome states for document OCR/handwriting recognition."""

    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"
    EMPTY = "empty"
    FAILED = "failed"


class OCRProviderType(str, Enum):
    """Supported or planned OCR provider identifiers."""

    GEMINI_VISION = "gemini_vision"
    MOCK = "mock"
    UNSPECIFIED = "unspecified"


class OCRBlockType(str, Enum):
    """Semantic classification of a recognized text block when reported by a provider."""

    MATH_EXPRESSION = "math_expression"
    EQUATION = "equation"
    TEXT = "text"
    MIXED = "mixed"
    UNKNOWN = "unknown"


class OCRTextBlock(NyayaBaseSchema):
    """Single recognized text or math block within a page (optional bbox & confidence)."""

    reading_order: int = Field(ge=0, le=MAX_BLOCKS_PER_PAGE - 1)
    text: str = Field(min_length=1, max_length=MAX_BLOCK_TEXT_LEN)
    block_type: OCRBlockType = OCRBlockType.UNKNOWN
    bounding_box: BoundingBox | None = None
    confidence: ConfidenceScore | None = None


class OCRPageResult(NyayaBaseSchema):
    """Per-page recognition output preserving original page identity and uncertainty."""

    page_index: int = Field(ge=0, le=MAX_OCR_PAGES - 1)
    page_number: int = Field(ge=1, le=MAX_OCR_PAGES)
    extracted_text: str = Field(default="", max_length=MAX_PAGE_TEXT_LEN)
    blocks: list[OCRTextBlock] = Field(default_factory=list, max_length=MAX_BLOCKS_PER_PAGE)
    confidence: ConfidenceScore | None = None
    warnings: list[str] = Field(default_factory=list)
    error_code: str | None = Field(default=None, max_length=100)
    error_message: str | None = Field(default=None, max_length=500)
    requires_human_review: bool = False

    @model_validator(mode="after")
    def _validate_page_result(self) -> "OCRPageResult":
        if self.page_number != self.page_index + 1:
            raise ValueError("page_number must equal page_index + 1.")

        if self.blocks:
            expected_orders = list(range(len(self.blocks)))
            actual_orders = [b.reading_order for b in self.blocks]
            if actual_orders != expected_orders:
                raise ValueError(
                    "Text blocks must have strictly sequential reading_order starting at 0."
                )

        if self.error_code is not None and not self.requires_human_review:
            raise ValueError(
                "requires_human_review must be True when an OCR page error_code is present."
            )

        if (
            self.confidence is not None
            and self.confidence < DEFAULT_LOW_CONFIDENCE_THRESHOLD
            and not self.requires_human_review
        ):
            raise ValueError(
                "requires_human_review must be True when recognition confidence is below "
                f"{DEFAULT_LOW_CONFIDENCE_THRESHOLD}."
            )

        return self


class OCRRecognitionRequest(NyayaBaseSchema):
    """Structured input contract passed to an OCR provider adapter."""

    document: OCRReadyDocument
    submission_id: IdentifierStr | None = None
    preferred_variant: PreferredOCRVariant = PreferredOCRVariant.GRAYSCALE
    language_hint: str = Field(default="en", min_length=2, max_length=16)
    low_confidence_threshold: ConfidenceScore = DEFAULT_LOW_CONFIDENCE_THRESHOLD


class OCRRecognitionResult(NyayaBaseSchema):
    """Document-level OCR recognition result contract for downstream evaluation & teacher review."""

    submission_id: IdentifierStr | None = None
    status: OCRStatus
    provider: OCRProviderType
    is_mock: bool = False
    page_count: int = Field(default=0, ge=0, le=MAX_OCR_PAGES)
    pages: list[OCRPageResult] = Field(default_factory=list, max_length=MAX_OCR_PAGES)
    warnings: list[str] = Field(default_factory=list)
    requires_human_review: bool = False
    error_code: str | None = Field(default=None, max_length=100)
    error_message: str | None = Field(default=None, max_length=500)
    processing_metadata: dict[str, str | int | float | bool] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_recognition_result(self) -> "OCRRecognitionResult":
        # Prevent accidental secret/credential leakage in processing_metadata
        for key in self.processing_metadata:
            lowered = key.lower()
            if any(bad in lowered for bad in _FORBIDDEN_METADATA_SUBSTRINGS):
                raise ValueError(
                    f"Sensitive metadata key '{key}' is not permitted in OCRRecognitionResult."
                )

        if self.provider == OCRProviderType.MOCK and not self.is_mock:
            raise ValueError("is_mock must be True when provider is 'mock'.")

        if self.status == OCRStatus.FAILED:
            if not self.error_code:
                raise ValueError("error_code is required when OCR status is 'failed'.")
            if self.page_count != 0 or self.pages:
                raise ValueError("Failed OCR result must not return partial pages.")
            if not self.requires_human_review:
                raise ValueError("requires_human_review must be True when OCR status is 'failed'.")
            return self

        if self.error_code is not None:
            raise ValueError("error_code must be None unless OCR status is 'failed'.")

        if self.status == OCRStatus.EMPTY:
            if not self.requires_human_review:
                raise ValueError("requires_human_review must be True when OCR status is 'empty'.")
            if len(self.pages) != self.page_count:
                raise ValueError("page_count must match len(pages).")
            return self

        # COMPLETED or COMPLETED_WITH_WARNINGS
        if self.page_count < 1 or len(self.pages) != self.page_count:
            raise ValueError("page_count must match non-empty pages list.")
        if [p.page_index for p in self.pages] != list(range(self.page_count)):
            raise ValueError("OCR pages must be strictly ordered from page_index 0.")

        any_page_needs_review = any(p.requires_human_review for p in self.pages)
        if self.status == OCRStatus.COMPLETED:
            if any_page_needs_review or self.requires_human_review or self.warnings:
                raise ValueError(
                    "status must be 'completed_with_warnings' when warnings or human review apply."
                )
        elif self.status == OCRStatus.COMPLETED_WITH_WARNINGS:
            if not self.requires_human_review:
                raise ValueError(
                    "requires_human_review must be True when status is 'completed_with_warnings'."
                )

        return self
