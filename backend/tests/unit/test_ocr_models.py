"""Unit tests for OCR architecture, provider protocol, and recognition data contracts (Step 4.1)."""

import io
import json
import sys
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.document_processing import (
    OCRReadyDocument,
    PreferredOCRVariant,
    prepare_document_for_ocr,
    validate_document,
)
from app.integrations.ocr import (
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
from app.schemas import BoundingBox


def _make_ocr_ready_doc(page_count: int = 1) -> OCRReadyDocument:
    if page_count == 1:
        img = Image.new("RGB", (200, 200), color=(248, 248, 248))
        draw = ImageDraw.Draw(img)
        for y in range(20, 180, 20):
            draw.line([(20, y), (180, y)], fill=(20, 20, 20), width=2)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        raw = buf.getvalue()
        val = validate_document(raw, filename="page.png", content_type="image/png")
    else:
        doc = pymupdf.open()
        for _ in range(page_count):
            page = doc.new_page(width=300, height=300)
            for y in range(30, 270, 25):
                page.draw_line((20, y), (280, y), color=(0, 0, 0), width=2)
        raw = doc.tobytes()
        doc.close()
        val = validate_document(raw, filename="multi.pdf", content_type="application/pdf")

    prep = prepare_document_for_ocr(raw, val)
    assert prep.document is not None
    return prep.document


def test_valid_ocr_request_and_response_with_multiple_pages() -> None:
    """1, 2, 3, 4, 5, 6, 7, 18: Valid request/response, multi-page ordering, blocks, bboxes, IDs."""
    doc = _make_ocr_ready_doc(page_count=2)
    req = OCRRecognitionRequest(
        document=doc,
        submission_id="sub_assign_101",
        preferred_variant=PreferredOCRVariant.GRAYSCALE,
        language_hint="en",
    )
    assert req.submission_id == "sub_assign_101"
    assert req.document.page_count == 2

    page0 = OCRPageResult(
        page_index=0,
        page_number=1,
        extracted_text="2x + 4 = 10\n2x = 6",
        blocks=[
            OCRTextBlock(
                reading_order=0,
                text="2x + 4 = 10",
                block_type=OCRBlockType.EQUATION,
                bounding_box=BoundingBox(x=0.1, y=0.1, width=0.4, height=0.08),
                confidence=0.95,
            ),
            OCRTextBlock(
                reading_order=1,
                text="2x = 6",
                block_type=OCRBlockType.EQUATION,
                bounding_box=None,  # Optional bbox remains None when unavailable
                confidence=None,    # Missing confidence remains None
            ),
        ],
        confidence=0.92,
    )
    page1 = OCRPageResult(
        page_index=1,
        page_number=2,
        extracted_text="x = 3",
        blocks=[OCRTextBlock(reading_order=0, text="x = 3", block_type=OCRBlockType.EQUATION)],
        confidence=None,  # 10: Missing page confidence stays None
    )

    res = OCRRecognitionResult(
        submission_id="sub_assign_101",
        status=OCRStatus.COMPLETED,
        provider=OCRProviderType.GEMINI_VISION,
        page_count=2,
        pages=[page0, page1],
        processing_metadata={"model_family": "gemini-free"},
    )
    assert res.submission_id == "sub_assign_101"
    assert [p.page_index for p in res.pages] == [0, 1]
    assert [p.page_number for p in res.pages] == [1, 2]
    assert res.pages[0].blocks[1].bounding_box is None
    assert res.pages[0].blocks[1].confidence is None
    assert res.pages[1].confidence is None
    assert validate_provider_response(res, req) == res


def test_validation_bbox_confidence_ordering_warnings_and_extra_fields() -> None:
    """8, 9, 11, 12, 16: Strict validation on bbox, confidence, block/page ordering, extra fields."""
    # Invalid bounding box (x + width > 1.0)
    with pytest.raises(ValidationError):
        OCRTextBlock(
            reading_order=0,
            text="x = 3",
            bounding_box=BoundingBox(x=0.8, y=0.1, width=0.4, height=0.1),
        )

    # Invalid confidence (> 1.0)
    with pytest.raises(ValidationError):
        OCRTextBlock(reading_order=0, text="x = 3", confidence=1.5)

    # Out-of-order text blocks rejected
    with pytest.raises(ValidationError, match="strictly sequential reading_order"):
        OCRPageResult(
            page_index=0,
            page_number=1,
            blocks=[
                OCRTextBlock(reading_order=1, text="b"),
                OCRTextBlock(reading_order=0, text="a"),
            ],
        )

    # Low recognition confidence MUST require human review
    with pytest.raises(ValidationError, match="requires_human_review must be True"):
        OCRPageResult(
            page_index=0,
            page_number=1,
            extracted_text="2x = ?",
            confidence=0.45,
            requires_human_review=False,
        )

    # Valid low-confidence page -> document MUST be COMPLETED_WITH_WARNINGS + human review
    low_page = OCRPageResult(
        page_index=0,
        page_number=1,
        extracted_text="2x = ?",
        confidence=0.45,
        warnings=["Faint handwriting on line 2."],
        requires_human_review=True,
    )
    with pytest.raises(ValidationError, match="completed_with_warnings"):
        OCRRecognitionResult(
            status=OCRStatus.COMPLETED,
            provider=OCRProviderType.GEMINI_VISION,
            page_count=1,
            pages=[low_page],
            requires_human_review=False,
        )

    warn_res = OCRRecognitionResult(
        status=OCRStatus.COMPLETED_WITH_WARNINGS,
        provider=OCRProviderType.GEMINI_VISION,
        page_count=1,
        pages=[low_page],
        warnings=["Faint handwriting on line 2."],
        requires_human_review=True,
    )
    assert warn_res.requires_human_review is True

    # Strict extra-field rejection & secret key rejection in metadata
    with pytest.raises(ValidationError):
        OCRTextBlock(reading_order=0, text="x=1", unknown_field="nope")  # type: ignore[call-arg]

    with pytest.raises(ValidationError, match="Sensitive metadata key"):
        OCRRecognitionResult(
            status=OCRStatus.EMPTY,
            provider=OCRProviderType.GEMINI_VISION,
            requires_human_review=True,
            processing_metadata={"gemini_api_key": "leaked"},
        )


def test_empty_failed_invalid_provider_response_and_mock_provider() -> None:
    """13, 14, 15, 19, 20: Empty, failed, malformed provider response, and non-fabricating mock."""
    doc = _make_ocr_ready_doc(page_count=1)
    req = OCRRecognitionRequest(document=doc, submission_id="sub_202")

    # MockOCRProvider conforms to OCRProvider protocol and NEVER fabricates text by default
    mock = MockOCRProvider()
    assert isinstance(mock, OCRProvider)
    assert mock.provider_type == OCRProviderType.MOCK

    empty_res = mock.recognize(req)
    assert empty_res.status == OCRStatus.EMPTY
    assert empty_res.is_mock is True
    assert empty_res.requires_human_review is True
    assert empty_res.pages == []
    assert empty_res.submission_id == "sub_202"

    # Mock with explicit canned page still marks is_mock=True
    canned = [OCRPageResult(page_index=0, page_number=1, extracted_text="x = 3")]
    mock_canned = MockOCRProvider(canned_pages=canned)
    canned_res = validate_provider_response(mock_canned.recognize(req), req)
    assert canned_res.status == OCRStatus.COMPLETED
    assert canned_res.is_mock is True
    assert canned_res.pages[0].extracted_text == "x = 3"

    # Malformed provider output safely caught by validate_provider_response
    bad_resp = validate_provider_response({"raw": "garbage"}, req)
    assert bad_resp.status == OCRStatus.FAILED
    assert bad_resp.error_code == "invalid_provider_response"
    assert bad_resp.requires_human_review is True
    assert bad_resp.pages == []

    # Page count mismatch caught safely
    two_page_doc = _make_ocr_ready_doc(page_count=2)
    req_two = OCRRecognitionRequest(document=two_page_doc, submission_id="sub_202")
    mismatch = validate_provider_response(canned_res, req_two)
    assert mismatch.status == OCRStatus.FAILED
    assert mismatch.error_code == "page_count_mismatch"
    assert mismatch.requires_human_review is True


def test_json_serialization_roundtrip() -> None:
    """17: OCRRecognitionResult serializes and deserializes cleanly to/from JSON."""
    res = OCRRecognitionResult(
        submission_id="sub_json_1",
        status=OCRStatus.COMPLETED,
        provider=OCRProviderType.GEMINI_VISION,
        page_count=1,
        pages=[
            OCRPageResult(
                page_index=0,
                page_number=1,
                extracted_text="x + 2 = 5",
                blocks=[
                    OCRTextBlock(
                        reading_order=0,
                        text="x + 2 = 5",
                        block_type=OCRBlockType.EQUATION,
                        bounding_box=BoundingBox(x=0.05, y=0.1, width=0.3, height=0.05),
                        confidence=0.91,
                    )
                ],
                confidence=0.91,
            )
        ],
    )
    raw_json = res.model_dump_json()
    parsed = json.loads(raw_json)
    assert parsed["submission_id"] == "sub_json_1"
    assert parsed["status"] == "completed"
    assert OCRRecognitionResult.model_validate_json(raw_json) == res
