"""OCR architecture, provider protocol, and strict recognition data contracts (Step 4.1)."""

from app.integrations.ocr.gemini_provider import (
    OCR_SYSTEM_INSTRUCTION,
    GeminiVisionOCRProvider,
)
from app.integrations.ocr.models import (
    DEFAULT_LOW_CONFIDENCE_THRESHOLD,
    MAX_BLOCK_TEXT_LEN,
    MAX_BLOCKS_PER_PAGE,
    MAX_OCR_PAGES,
    MAX_PAGE_TEXT_LEN,
    OCRBlockType,
    OCRPageResult,
    OCRProviderType,
    OCRRecognitionRequest,
    OCRRecognitionResult,
    OCRStatus,
    OCRTextBlock,
)
from app.integrations.ocr.provider import (
    MockOCRProvider,
    OCRProvider,
    validate_provider_response,
)

__all__ = [
    "DEFAULT_LOW_CONFIDENCE_THRESHOLD",
    "GeminiVisionOCRProvider",
    "MAX_BLOCKS_PER_PAGE",
    "MAX_BLOCK_TEXT_LEN",
    "MAX_OCR_PAGES",
    "MAX_PAGE_TEXT_LEN",
    "MockOCRProvider",
    "OCRBlockType",
    "OCRPageResult",
    "OCRProvider",
    "OCRProviderType",
    "OCRRecognitionRequest",
    "OCRRecognitionResult",
    "OCRStatus",
    "OCRTextBlock",
    "OCR_SYSTEM_INSTRUCTION",
    "validate_provider_response",
]
