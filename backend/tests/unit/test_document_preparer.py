"""Unit tests for the unified OCR-ready document preparation orchestrator (Step 3.5)."""

import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pymupdf
import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.document_processing import (
    DocumentFormat,
    DocumentPreparationResult,
    DocumentPreparationStatus,
    DocumentQualityAssessmentResult,
    DocumentQualityStatus,
    DocumentValidationErrorCode,
    DocumentValidationResult,
    PreferredOCRVariant,
    PreprocessingErrorCode,
    PreprocessingOptions,
    PreprocessingResult,
    PreprocessingStatus,
    prepare_document_for_ocr,
    validate_document,
)


def _make_good_png(size: tuple[int, int] = (200, 200)) -> bytes:
    img = Image.new("RGB", size, color=(248, 248, 248))
    draw = ImageDraw.Draw(img)
    for y in range(20, size[1] - 20, 18):
        draw.line([(20, y), (size[0] - 20, y)], fill=(20, 20, 20), width=2)
    for x in range(30, size[0] - 30, 40):
        draw.line([(x, 20), (x, size[1] - 20)], fill=(20, 20, 20), width=1)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_dark_png(size: tuple[int, int] = (200, 200)) -> bytes:
    img = Image.new("RGB", size, color=(25, 25, 25))
    draw = ImageDraw.Draw(img)
    for y in range(20, size[1] - 20, 20):
        draw.line([(20, y), (size[0] - 20, y)], fill=(50, 50, 50), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_pdf_with_lines(page_count: int = 2, *, include_blank_last: bool = False) -> bytes:
    doc = pymupdf.open()
    for i in range(page_count):
        page = doc.new_page(width=300, height=300)
        if not (include_blank_last and i == page_count - 1):
            for y in range(30, 270, 24):
                page.draw_line((20, y), (280, y), color=(0, 0, 0), width=2.5)
    data = doc.tobytes()
    doc.close()
    return data


def test_single_page_image_ready_and_variants_preserved() -> None:
    """1, 4, 5, 6, 7, 8, 9, 11, 24: Valid good image prepares as READY with all variants intact."""
    png_bytes = _make_good_png((200, 200))
    val = validate_document(png_bytes, filename="good.png", content_type="image/png")
    opts = PreprocessingOptions(enable_contrast=True, enable_threshold=True)

    res = prepare_document_for_ocr(png_bytes, val, preprocessing_options=opts)

    assert res.status == DocumentPreparationStatus.READY
    assert res.error_code is None
    assert res.warnings == []
    assert res.document is not None
    doc = res.document
    assert doc.source_format == DocumentFormat.PNG
    assert doc.file_size_bytes == len(png_bytes)
    assert doc.page_count == 1
    assert doc.render_dpi is None
    assert doc.ocr_completed is False
    assert doc.problematic_page_numbers == []

    p = doc.pages[0]
    assert p.page_index == 0
    assert p.page_number == 1
    assert p.original_image_bytes == png_bytes
    assert p.rgb_image_bytes
    assert p.grayscale_image_bytes
    assert p.threshold_image_bytes is not None
    assert p.preferred_ocr_variant == PreferredOCRVariant.GRAYSCALE
    assert p.preferred_image_bytes == p.grayscale_image_bytes
    assert p.quality_assessment.status == DocumentQualityStatus.GOOD


def test_multi_page_pdf_ordering_and_ready_with_warnings() -> None:
    """2, 3, 10, 12: Multi-page PDF with blank last page yields READY_WITH_WARNINGS (not FAILED)."""
    pdf_bytes = _make_pdf_with_lines(page_count=3, include_blank_last=True)
    val = validate_document(pdf_bytes, filename="exam.pdf", content_type="application/pdf")

    res = prepare_document_for_ocr(pdf_bytes, val, render_dpi=150)

    assert res.status == DocumentPreparationStatus.READY_WITH_WARNINGS
    assert res.error_code is None
    assert res.document is not None
    doc = res.document
    assert doc.source_format == DocumentFormat.PDF
    assert doc.page_count == 3
    assert doc.render_dpi == 150
    assert doc.ocr_completed is False
    assert [p.page_index for p in doc.pages] == [0, 1, 2]
    assert [p.page_number for p in doc.pages] == [1, 2, 3]
    assert 3 in doc.problematic_page_numbers
    assert len(res.warnings) >= 1

    # Poor-quality single image also produces READY_WITH_WARNINGS, never FAILED
    dark_bytes = _make_dark_png()
    val_dark = validate_document(dark_bytes, filename="dark.png")
    res_dark = prepare_document_for_ocr(dark_bytes, val_dark)
    assert res_dark.status == DocumentPreparationStatus.READY_WITH_WARNINGS
    assert res_dark.document is not None
    assert res_dark.document.problematic_page_numbers == [1]


def test_stage_failures_invalid_and_empty_inputs_all_or_nothing() -> None:
    """13, 14, 15, 16, 17, 18, 22, 23: Stage failures & bad inputs fail all-or-nothing safely."""
    png_bytes = _make_good_png()
    val_ok = validate_document(png_bytes, filename="ok.png")

    # 16, 17: Invalid validation / empty bytes
    bad_val = DocumentValidationResult(
        is_valid=False,
        file_size_bytes=0,
        error_code=DocumentValidationErrorCode.EMPTY_FILE,
        message="Empty.",
    )
    r_bad_val = prepare_document_for_ocr(b"", bad_val)
    assert r_bad_val.status == DocumentPreparationStatus.FAILED
    assert r_bad_val.document is None
    assert r_bad_val.error_code == "invalid_input"

    r_empty = prepare_document_for_ocr(b"", val_ok)
    assert r_empty.status == DocumentPreparationStatus.FAILED
    assert r_empty.document is None

    # 13, 23: Extraction failure (enforced resource limit)
    r_ext_fail = prepare_document_for_ocr(png_bytes, val_ok, max_image_width=50)
    assert r_ext_fail.status == DocumentPreparationStatus.FAILED
    assert r_ext_fail.document is None
    assert r_ext_fail.error_code == "render_limit_exceeded"

    # 14: Preprocessing failure
    fake_prep_fail = PreprocessingResult(
        status=PreprocessingStatus.FAILED,
        page_count=0,
        pages=[],
        error_code=PreprocessingErrorCode.PREPROCESSING_FAILED,
        message="Preprocessing failed safely.",
    )
    with patch(
        "app.document_processing.document_preparer.preprocess_document_pages",
        return_value=fake_prep_fail,
    ):
        r_prep_fail = prepare_document_for_ocr(png_bytes, val_ok)
    assert r_prep_fail.status == DocumentPreparationStatus.FAILED
    assert r_prep_fail.document is None
    assert r_prep_fail.error_code == "preprocessing_failed"
    assert "Traceback" not in r_prep_fail.message

    # 15: Quality assessment failure
    fake_qual_fail = DocumentQualityAssessmentResult(
        status=DocumentQualityStatus.FAILED,
        page_count=0,
        pages=[],
        error_code="corrupt_image",
        message="Quality check failed safely.",
    )
    with patch(
        "app.document_processing.document_preparer.assess_document_quality",
        return_value=fake_qual_fail,
    ):
        r_qual_fail = prepare_document_for_ocr(png_bytes, val_ok)
    assert r_qual_fail.status == DocumentPreparationStatus.FAILED
    assert r_qual_fail.document is None
    assert r_qual_fail.error_code == "corrupt_image"


def test_determinism_json_serialization_no_disk_writes_and_invariants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """19, 20, 21: Deterministic metadata, JSON round-trip, zero disk writes, strict invariants."""
    monkeypatch.chdir(tmp_path)
    png_bytes = _make_good_png((180, 180))
    val = validate_document(png_bytes, filename="det.png")

    r1 = prepare_document_for_ocr(png_bytes, val)
    r2 = prepare_document_for_ocr(png_bytes, val)
    assert r1 == r2
    assert list(tmp_path.iterdir()) == []

    # JSON serialization & deserialization roundtrip
    raw_json = r1.model_dump_json()
    parsed = json.loads(raw_json)
    assert parsed["status"] == "ready"
    assert parsed["document"]["ocr_completed"] is False
    assert DocumentPreparationResult.model_validate_json(raw_json) == r1

    # Strict contract: FAILED cannot carry a document
    with pytest.raises(ValidationError, match="must not return an OCRReadyDocument"):
        DocumentPreparationResult(
            status=DocumentPreparationStatus.FAILED,
            document=r1.document,
            error_code="some_error",
            message="Invalid failed state.",
        )
