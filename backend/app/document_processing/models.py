"""Structured Pydantic contracts for secure PDF and image upload validation."""

from enum import Enum
from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from app.schemas.common import NyayaBaseSchema


class DocumentFormat(str, Enum):
    """Supported upload document formats."""

    PDF = "pdf"
    PNG = "png"
    JPEG = "jpeg"
    WEBP = "webp"
    BMP = "bmp"
    TIFF = "tiff"
    GIF = "gif"
    HEIC = "heic"


class DocumentValidationErrorCode(str, Enum):
    """Safe, structured error codes for rejected document uploads."""

    EMPTY_FILE = "empty_file"
    FILE_TOO_LARGE = "file_too_large"
    UNSUPPORTED_FORMAT = "unsupported_format"
    EXTENSION_MISMATCH = "extension_mismatch"
    MIME_MISMATCH = "mime_mismatch"
    CORRUPT_PDF = "corrupt_pdf"
    EMPTY_PDF = "empty_pdf"
    ENCRYPTED_PDF = "encrypted_pdf"
    TOO_MANY_PAGES = "too_many_pages"
    CORRUPT_IMAGE = "corrupt_image"
    IMAGE_DIMENSIONS_EXCEEDED = "image_dimensions_exceeded"
    INVALID_INPUT = "invalid_input"


class DocumentValidationResult(NyayaBaseSchema):
    """Structured result of validating an uploaded PDF or image in memory.

    Never exposes raw exceptions, filesystem paths, or misleading metadata
    for rejected documents.
    """

    is_valid: bool
    detected_format: DocumentFormat | None = None
    detected_mime_type: str | None = None
    file_size_bytes: int = Field(ge=0)
    page_count: int | None = Field(default=None, ge=1)
    image_width: int | None = Field(default=None, ge=1)
    image_height: int | None = Field(default=None, ge=1)
    error_code: DocumentValidationErrorCode | None = None
    message: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _validate_result_consistency(self) -> "DocumentValidationResult":
        if self.is_valid:
            if self.error_code is not None:
                raise ValueError("error_code must be None when document is valid.")
            if self.detected_format is None or self.detected_mime_type is None:
                raise ValueError(
                    "detected_format and detected_mime_type are required when document is valid."
                )
        else:
            if self.error_code is None:
                raise ValueError("error_code is required when document is invalid.")
            if any(
                val is not None
                for val in (
                    self.detected_format,
                    self.detected_mime_type,
                    self.page_count,
                    self.image_width,
                    self.image_height,
                )
            ):
                raise ValueError(
                    "Rejected document results must not include detected format or structural metadata."
                )
        return self


class PageExtractionStatus(str, Enum):
    """Explicit outcome states for in-memory document page extraction."""

    SUCCESS = "success"
    FAILED = "failed"


class PageExtractionErrorCode(str, Enum):
    """Safe, structured error codes for failed page extraction."""

    INVALID_DOCUMENT = "invalid_document"
    INVALID_DPI = "invalid_dpi"
    RENDER_LIMIT_EXCEEDED = "render_limit_exceeded"
    PDF_EXTRACTION_FAILED = "pdf_extraction_failed"
    IMAGE_PREPARATION_FAILED = "image_preparation_failed"


class ExtractedPage(NyayaBaseSchema):
    """In-memory RGB image representation of a single extracted document page."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
        ser_json_bytes="base64",
        val_json_bytes="base64",
    )

    page_index: int = Field(ge=0)
    page_number: int = Field(ge=1)
    image_format: DocumentFormat
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    image_bytes: bytes = Field(min_length=1)
    source_format: DocumentFormat
    render_dpi: int | None = Field(default=None, ge=72, le=600)

    @model_validator(mode="after")
    def _validate_page_numbering(self) -> "ExtractedPage":
        if self.page_number != self.page_index + 1:
            raise ValueError("page_number must equal page_index + 1.")
        if self.image_format == DocumentFormat.PDF:
            raise ValueError("ExtractedPage image_format must be an image format.")
        if self.source_format == DocumentFormat.PDF and self.render_dpi is None:
            raise ValueError("render_dpi is required for pages extracted from a PDF.")
        if self.source_format != DocumentFormat.PDF and self.render_dpi is not None:
            raise ValueError("render_dpi must be None for image uploads.")
        return self


class PageExtractionResult(NyayaBaseSchema):
    """Structured result of extracting pages from a validated PDF or image.

    Never reports partial success: if any page fails, status is 'failed',
    page_count is 0, and pages is empty.
    """

    status: PageExtractionStatus
    source_format: DocumentFormat | None = None
    page_count: int = Field(default=0, ge=0)
    pages: list[ExtractedPage] = Field(default_factory=list)
    error_code: PageExtractionErrorCode | None = None
    message: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _validate_extraction_consistency(self) -> "PageExtractionResult":
        if self.status == PageExtractionStatus.SUCCESS:
            if self.error_code is not None:
                raise ValueError("error_code must be None when extraction succeeds.")
            if self.source_format is None:
                raise ValueError("source_format is required when extraction succeeds.")
            if self.page_count < 1 or len(self.pages) != self.page_count:
                raise ValueError("page_count must match non-empty pages list on success.")
            expected_indices = list(range(self.page_count))
            actual_indices = [p.page_index for p in self.pages]
            if actual_indices != expected_indices:
                raise ValueError("Extracted pages must be strictly ordered from index 0.")
        else:
            if self.error_code is None:
                raise ValueError("error_code is required when extraction fails.")
            if self.page_count != 0 or self.pages:
                raise ValueError(
                    "Failed extraction must not return partial pages (page_count must be 0)."
                )
        return self


class PreprocessingStatus(str, Enum):
    """Explicit outcome states for in-memory image preprocessing."""

    SUCCESS = "success"
    FAILED = "failed"


class PreprocessingErrorCode(str, Enum):
    """Safe, structured error codes for failed image preprocessing."""

    INVALID_INPUT = "invalid_input"
    INVALID_OPTIONS = "invalid_options"
    IMAGE_LIMIT_EXCEEDED = "image_limit_exceeded"
    PREPROCESSING_FAILED = "preprocessing_failed"


class PreprocessingOperation(str, Enum):
    """Supported deterministic Pillow preprocessing operations."""

    RGB_NORMALIZE = "rgb_normalize"
    GRAYSCALE = "grayscale"
    CONTRAST_ENHANCE = "contrast_enhance"
    LIGHT_DENOISE = "light_denoise"
    CONSERVATIVE_THRESHOLD = "conservative_threshold"


class PreprocessingOptions(NyayaBaseSchema):
    """Conservative, configurable preprocessing options."""

    enable_contrast: bool = True
    contrast_factor: float = Field(default=1.15, ge=1.0, le=2.0, allow_inf_nan=False)
    enable_denoise: bool = False
    enable_threshold: bool = False
    threshold_value: int = Field(default=180, ge=1, le=254)


class PreprocessedPage(NyayaBaseSchema):
    """Preserves original ExtractedPage alongside candidate processed variants in memory."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
        ser_json_bytes="base64",
        val_json_bytes="base64",
    )

    page_index: int = Field(ge=0)
    page_number: int = Field(ge=1)
    original_page: ExtractedPage
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    rgb_bytes: bytes = Field(min_length=1)
    grayscale_bytes: bytes = Field(min_length=1)
    threshold_bytes: bytes | None = None
    applied_operations: list[PreprocessingOperation] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_preprocessed_page(self) -> "PreprocessedPage":
        if self.page_number != self.page_index + 1:
            raise ValueError("page_number must equal page_index + 1.")
        if self.page_index != self.original_page.page_index:
            raise ValueError("page_index must match original_page.page_index.")
        if self.page_number != self.original_page.page_number:
            raise ValueError("page_number must match original_page.page_number.")
        return self


class PreprocessingResult(NyayaBaseSchema):
    """All-or-nothing result of preprocessing extracted document pages."""

    status: PreprocessingStatus
    page_count: int = Field(default=0, ge=0)
    pages: list[PreprocessedPage] = Field(default_factory=list)
    options: PreprocessingOptions | None = None
    error_code: PreprocessingErrorCode | None = None
    message: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _validate_preprocessing_consistency(self) -> "PreprocessingResult":
        if self.status == PreprocessingStatus.SUCCESS:
            if self.error_code is not None:
                raise ValueError("error_code must be None when preprocessing succeeds.")
            if self.page_count < 1 or len(self.pages) != self.page_count:
                raise ValueError("page_count must match non-empty pages list on success.")
            if [p.page_index for p in self.pages] != list(range(self.page_count)):
                raise ValueError("Preprocessed pages must be strictly ordered from index 0.")
        else:
            if self.error_code is None:
                raise ValueError("error_code is required when preprocessing fails.")
            if self.page_count != 0 or self.pages:
                raise ValueError(
                    "Failed preprocessing must not return partial pages (page_count must be 0)."
                )
        return self


class DocumentQualityStatus(str, Enum):
    """Heuristic visual-quality status (distinguishes poor visual quality from technical failure)."""

    GOOD = "good"
    ACCEPTABLE = "acceptable"
    POOR = "poor"
    FAILED = "failed"


class QualityIssueCode(str, Enum):
    """Measurable Pillow-based visual quality issue codes."""

    BLANK_OR_NEARLY_BLANK = "blank_or_nearly_blank"
    LOW_CONTRAST = "low_contrast"
    TOO_DARK = "too_dark"
    TOO_BRIGHT = "too_bright"
    POTENTIALLY_BLURRY = "potentially_blurry"


class QualityIssue(NyayaBaseSchema):
    """Explainable visual-quality warning with a practical recommendation."""

    code: QualityIssueCode
    explanation: str = Field(min_length=1, max_length=500)
    recommendation: str = Field(min_length=1, max_length=500)


class PageQualityMetrics(NyayaBaseSchema):
    """Transparent, deterministic Pillow-computed grayscale image statistics."""

    mean_brightness: float = Field(ge=0.0, le=255.0, allow_inf_nan=False)
    contrast_std: float = Field(ge=0.0, le=255.0, allow_inf_nan=False)
    edge_intensity: float = Field(ge=0.0, le=255.0, allow_inf_nan=False)
    near_white_ratio: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    near_black_ratio: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    content_signal_ratio: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)


class PageQualityAssessment(NyayaBaseSchema):
    """Per-page heuristic visual-quality assessment preserving original page numbering."""

    page_index: int = Field(ge=0)
    page_number: int = Field(ge=1)
    status: DocumentQualityStatus
    metrics: PageQualityMetrics
    issues: list[QualityIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_page_quality(self) -> "PageQualityAssessment":
        if self.page_number != self.page_index + 1:
            raise ValueError("page_number must equal page_index + 1.")
        if self.status == DocumentQualityStatus.FAILED:
            raise ValueError("PageQualityAssessment status cannot be 'failed'.")
        if self.status == DocumentQualityStatus.GOOD and self.issues:
            raise ValueError("Page status cannot be 'good' when quality issues are present.")
        return self


class DocumentQualityAssessmentResult(NyayaBaseSchema):
    """Overall heuristic document-quality assessment (NOT an OCR confidence score)."""

    status: DocumentQualityStatus
    page_count: int = Field(default=0, ge=0)
    pages: list[PageQualityAssessment] = Field(default_factory=list)
    problematic_page_numbers: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    is_heuristic: bool = True
    error_code: str | None = None
    message: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _validate_overall_quality(self) -> "DocumentQualityAssessmentResult":
        if self.status == DocumentQualityStatus.FAILED:
            if not self.error_code:
                raise ValueError("error_code is required when quality assessment fails.")
            if self.page_count != 0 or self.pages:
                raise ValueError("Failed quality assessment must not return partial page results.")
        else:
            if self.error_code is not None:
                raise ValueError("error_code must be None when quality assessment succeeds.")
            if self.page_count < 1 or len(self.pages) != self.page_count:
                raise ValueError("page_count must match non-empty pages list.")
            if [p.page_index for p in self.pages] != list(range(self.page_count)):
                raise ValueError("Page assessments must be strictly ordered from index 0.")
        return self


class DocumentPreparationStatus(str, Enum):
    """High-level readiness status for an OCR-ready document handoff."""

    READY = "ready"
    READY_WITH_WARNINGS = "ready_with_warnings"
    FAILED = "failed"


class PreferredOCRVariant(str, Enum):
    """Default candidate image variant recommended for downstream OCR consumption."""

    GRAYSCALE = "grayscale"
    RGB = "rgb"


class OCRReadyPage(NyayaBaseSchema):
    """Unified per-page handoff combining original, processed variants, and quality assessment.

    Reuses `PreprocessedPage` directly to avoid duplicating image byte buffers.
    """

    page_index: int = Field(ge=0)
    page_number: int = Field(ge=1)
    preprocessed_page: PreprocessedPage
    quality_assessment: PageQualityAssessment
    warnings: list[str] = Field(default_factory=list)
    preferred_ocr_variant: PreferredOCRVariant = PreferredOCRVariant.GRAYSCALE

    @model_validator(mode="after")
    def _validate_ocr_ready_page(self) -> "OCRReadyPage":
        if self.page_number != self.page_index + 1:
            raise ValueError("page_number must equal page_index + 1.")
        if self.page_index != self.preprocessed_page.page_index:
            raise ValueError("page_index must match preprocessed_page.page_index.")
        if self.page_index != self.quality_assessment.page_index:
            raise ValueError("page_index must match quality_assessment.page_index.")
        if self.page_number != self.preprocessed_page.page_number:
            raise ValueError("page_number must match preprocessed_page.page_number.")
        if self.page_number != self.quality_assessment.page_number:
            raise ValueError("page_number must match quality_assessment.page_number.")
        return self

    @property
    def original_image_bytes(self) -> bytes:
        return self.preprocessed_page.original_page.image_bytes

    @property
    def rgb_image_bytes(self) -> bytes:
        return self.preprocessed_page.rgb_bytes

    @property
    def grayscale_image_bytes(self) -> bytes:
        return self.preprocessed_page.grayscale_bytes

    @property
    def threshold_image_bytes(self) -> bytes | None:
        return self.preprocessed_page.threshold_bytes

    @property
    def preferred_image_bytes(self) -> bytes:
        if self.preferred_ocr_variant == PreferredOCRVariant.RGB:
            return self.preprocessed_page.rgb_bytes
        return self.preprocessed_page.grayscale_bytes

    @property
    def applied_operations(self) -> list[PreprocessingOperation]:
        return self.preprocessed_page.applied_operations


class OCRReadyDocument(NyayaBaseSchema):
    """Structured in-memory handoff contract for future OCR/handwriting recognition.

    Explicitly marks `ocr_completed=False` since OCR has not yet been performed.
    """

    source_format: DocumentFormat
    file_size_bytes: int = Field(ge=1)
    page_count: int = Field(ge=1)
    pages: list[OCRReadyPage] = Field(min_length=1)
    quality_assessment: DocumentQualityAssessmentResult
    problematic_page_numbers: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    render_dpi: int | None = Field(default=None, ge=72, le=600)
    preprocessing_options: PreprocessingOptions | None = None
    ocr_completed: Literal[False] = False

    @model_validator(mode="after")
    def _validate_ocr_ready_document(self) -> "OCRReadyDocument":
        if len(self.pages) != self.page_count:
            raise ValueError("page_count must match len(pages).")
        if [p.page_index for p in self.pages] != list(range(self.page_count)):
            raise ValueError("OCRReadyDocument pages must be strictly ordered from index 0.")
        return self


class DocumentPreparationResult(NyayaBaseSchema):
    """All-or-nothing result of preparing a validated document for future OCR."""

    status: DocumentPreparationStatus
    document: OCRReadyDocument | None = None
    error_code: str | None = None
    warnings: list[str] = Field(default_factory=list)
    message: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _validate_preparation_result(self) -> "DocumentPreparationResult":
        if self.status == DocumentPreparationStatus.FAILED:
            if self.document is not None:
                raise ValueError("Failed preparation must not return an OCRReadyDocument.")
            if not self.error_code:
                raise ValueError("error_code is required when preparation fails.")
        else:
            if self.document is None:
                raise ValueError("document is required when preparation succeeds.")
            if self.error_code is not None:
                raise ValueError("error_code must be None when preparation succeeds.")
            if self.status == DocumentPreparationStatus.READY and self.warnings:
                raise ValueError("status cannot be 'ready' when warnings are present.")
        return self
