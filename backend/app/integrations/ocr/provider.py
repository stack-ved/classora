"""Minimal OCR provider protocol, safe response validation, and test-only mock provider.

No external OCR or Gemini API calls are implemented in Step 4.1.
"""

from typing import Protocol, runtime_checkable

from app.integrations.ocr.models import (
    OCRPageResult,
    OCRProviderType,
    OCRRecognitionRequest,
    OCRRecognitionResult,
    OCRStatus,
)


@runtime_checkable
class OCRProvider(Protocol):
    """Minimal provider interface for future OCR/handwriting recognition adapters."""

    @property
    def provider_type(self) -> OCRProviderType:
        """Return the identifier for this OCR provider."""
        ...

    def recognize(self, request: OCRRecognitionRequest) -> OCRRecognitionResult:
        """Recognize text and mathematical content from an OCRReadyDocument."""
        ...


def validate_provider_response(
    response: object,
    request: OCRRecognitionRequest,
) -> OCRRecognitionResult:
    """Safely validate a provider's recognition output against the originating request.

    Prevents malformed provider responses or page-count mismatches from propagating
    raw exceptions downstream; never fabricates recognition content.
    """
    if not isinstance(response, OCRRecognitionResult):
        return OCRRecognitionResult(
            submission_id=request.submission_id,
            status=OCRStatus.FAILED,
            provider=OCRProviderType.UNSPECIFIED,
            page_count=0,
            pages=[],
            requires_human_review=True,
            error_code="invalid_provider_response",
            error_message="OCR provider returned a malformed recognition response.",
        )

    if request.submission_id is not None and response.submission_id != request.submission_id:
        return OCRRecognitionResult(
            submission_id=request.submission_id,
            status=OCRStatus.FAILED,
            provider=response.provider,
            is_mock=response.is_mock,
            page_count=0,
            pages=[],
            requires_human_review=True,
            error_code="submission_id_mismatch",
            error_message="OCR provider response submission_id did not match the request.",
        )

    if response.status in (OCRStatus.COMPLETED, OCRStatus.COMPLETED_WITH_WARNINGS):
        if response.page_count != request.document.page_count:
            return OCRRecognitionResult(
                submission_id=request.submission_id,
                status=OCRStatus.FAILED,
                provider=response.provider,
                is_mock=response.is_mock,
                page_count=0,
                pages=[],
                requires_human_review=True,
                error_code="page_count_mismatch",
                error_message=(
                    "OCR provider returned a page count that does not match the input document."
                ),
            )

    return response


class MockOCRProvider:
    """Deterministic, test-only mock OCR provider (explicitly marked `is_mock=True`).

    Never fabricates mathematical text, bounding boxes, or confidence values.
    If no explicit canned pages are provided, returns an EMPTY result requiring
    teacher review.
    """

    def __init__(self, canned_pages: list[OCRPageResult] | None = None) -> None:
        self._canned_pages = canned_pages

    @property
    def provider_type(self) -> OCRProviderType:
        return OCRProviderType.MOCK

    def recognize(self, request: OCRRecognitionRequest) -> OCRRecognitionResult:
        if not self._canned_pages:
            return OCRRecognitionResult(
                submission_id=request.submission_id,
                status=OCRStatus.EMPTY,
                provider=OCRProviderType.MOCK,
                is_mock=True,
                page_count=0,
                pages=[],
                warnings=[
                    "Mock OCR provider returned no text; real OCR is not implemented yet."
                ],
                requires_human_review=True,
                processing_metadata={"mock": True},
            )

        warnings = [w for p in self._canned_pages for w in p.warnings]
        needs_review = bool(warnings) or any(p.requires_human_review for p in self._canned_pages)
        status = (
            OCRStatus.COMPLETED_WITH_WARNINGS if needs_review else OCRStatus.COMPLETED
        )
        return OCRRecognitionResult(
            submission_id=request.submission_id,
            status=status,
            provider=OCRProviderType.MOCK,
            is_mock=True,
            page_count=len(self._canned_pages),
            pages=list(self._canned_pages),
            warnings=warnings,
            requires_human_review=needs_review,
            processing_metadata={"mock": True, "pages": len(self._canned_pages)},
        )
