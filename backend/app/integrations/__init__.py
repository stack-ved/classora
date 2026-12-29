"""External service integration adapters.

Current capabilities (Phase 4, Steps 4.1–4.2):
- OCR provider protocol, safe response validation, strict recognition contracts,
  and real Gemini Vision REST OCR adapter (`GeminiVisionOCRProvider`) in `app.integrations.ocr`
- Supabase integration is not implemented yet.
"""

from app.integrations.ocr import (
    GeminiVisionOCRProvider,
    MockOCRProvider,
    OCRBlockType,
    OCRPageResult,
    OCRProvider,
    OCRProviderType,
    OCRRecognitionRequest,
    OCRRecognitionResult,
    OCRStatus,
    OCRTextBlock,
    validate_provider_response,
)

__all__ = [
    "GeminiVisionOCRProvider",
    "MockOCRProvider",
    "OCRBlockType",
    "OCRPageResult",
    "OCRProvider",
    "OCRProviderType",
    "OCRRecognitionRequest",
    "OCRRecognitionResult",
    "OCRStatus",
    "OCRTextBlock",
    "validate_provider_response",
]
