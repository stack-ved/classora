"""Unit tests for in-memory PDF page extraction and PNG/JPEG image preparation (Step 3.2)."""

import io
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pymupdf
import pytest
from PIL import Image
from pydantic import ValidationError

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.document_processing import (
    DocumentFormat,
    DocumentValidationErrorCode,
    DocumentValidationResult,
    ExtractedPage,
    PageExtractionErrorCode,
    PageExtractionResult,
    PageExtractionStatus,
    extract_document_pages,
    validate_document,
)


def _make_pdf_bytes(page_sizes: list[tuple[float, float]] | None = None) -> bytes:
    sizes = page_sizes or [(595.0, 842.0)]
    doc = pymupdf.open()
    for idx, (w, h) in enumerate(sizes):
        page = doc.new_page(width=w, height=h)
        page.insert_text((50, 50), f"Page {idx + 1}: 2x + 4 = 10")
    data = doc.tobytes()
    doc.close()
    return data


def _make_image_bytes(
    fmt: str, size: tuple[int, int] = (240, 160), mode: str = "RGB"
) -> bytes:
    color = (255, 255, 255, 255) if mode == "RGBA" else (255, 255, 255) if mode == "RGB" else 255
    img = Image.new(mode, size, color=color)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def test_single_and_multi_page_pdf_extraction_ordering_aspect_ratio_and_rgb() -> None:
    """1, 2, 3, 4, 5, 6: Single/multi-page PDF ordering, indexing, aspect ratio, and RGB PNG."""
    # Single-page PDF
    single_pdf = _make_pdf_bytes([(400.0, 200.0)])  # 2:1 aspect ratio
    val_single = validate_document(single_pdf, filename="one.pdf")
    res_single = extract_document_pages(single_pdf, val_single, render_dpi=144)

    assert res_single.status == PageExtractionStatus.SUCCESS
    assert res_single.source_format == DocumentFormat.PDF
    assert res_single.page_count == 1
    assert len(res_single.pages) == 1
    page0 = res_single.pages[0]
    assert page0.page_index == 0
    assert page0.page_number == 1
    assert page0.image_format == DocumentFormat.PNG
    assert page0.render_dpi == 144
    # At 144 DPI (2x scale of 72pt): 400x200 pt -> 800x400 px (preserves 2:1 aspect ratio)
    assert page0.width == 800
    assert page0.height == 400
    with Image.open(io.BytesIO(page0.image_bytes)) as rendered_img:
        assert rendered_img.mode == "RGB"
        assert rendered_img.size == (800, 400)

    # Multi-page PDF with distinct page dimensions to confirm ordering is preserved
    multi_pdf = _make_pdf_bytes([(300.0, 400.0), (500.0, 250.0), (200.0, 200.0)])
    val_multi = validate_document(multi_pdf, filename="multi.pdf")
    res_multi = extract_document_pages(multi_pdf, val_multi, render_dpi=150)

    assert res_multi.status == PageExtractionStatus.SUCCESS
    assert res_multi.page_count == 3
    assert [p.page_index for p in res_multi.pages] == [0, 1, 2]
    assert [p.page_number for p in res_multi.pages] == [1, 2, 3]
    # Verify aspect ratios preserved in order: portrait (<1), landscape (>1), square (~1)
    assert res_multi.pages[0].width < res_multi.pages[0].height
    assert res_multi.pages[1].width > res_multi.pages[1].height
    assert res_multi.pages[2].width == res_multi.pages[2].height


def test_png_and_jpeg_single_page_preparation() -> None:
    """7, 8: Validated PNG (RGB & RGBA) and JPEG prepare cleanly as 1-page RGB representations."""
    png_rgb = _make_image_bytes("PNG", (300, 180), mode="RGB")
    val_png = validate_document(png_rgb, filename="hw.png", content_type="image/png")
    res_png = extract_document_pages(png_rgb, val_png)

    assert res_png.status == PageExtractionStatus.SUCCESS
    assert res_png.source_format == DocumentFormat.PNG
    assert res_png.page_count == 1
    assert res_png.pages[0].image_bytes == png_rgb  # Unnecessary re-encoding avoided
    assert res_png.pages[0].render_dpi is None
    assert res_png.pages[0].width == 300
    assert res_png.pages[0].height == 180

    # RGBA PNG is normalized to RGB cleanly
    png_rgba = _make_image_bytes("PNG", (120, 90), mode="RGBA")
    val_rgba = validate_document(png_rgba, filename="alpha.png")
    res_rgba = extract_document_pages(png_rgba, val_rgba)
    assert res_rgba.status == PageExtractionStatus.SUCCESS
    with Image.open(io.BytesIO(res_rgba.pages[0].image_bytes)) as out_img:
        assert out_img.mode == "RGB"
        assert out_img.size == (120, 90)

    jpg_bytes = _make_image_bytes("JPEG", (250, 200), mode="RGB")
    val_jpg = validate_document(jpg_bytes, filename="hw.jpg", content_type="image/jpeg")
    res_jpg = extract_document_pages(jpg_bytes, val_jpg)
    assert res_jpg.status == PageExtractionStatus.SUCCESS
    assert res_jpg.source_format == DocumentFormat.JPEG
    assert res_jpg.pages[0].image_format == DocumentFormat.JPEG
    assert res_jpg.pages[0].image_bytes == jpg_bytes
    assert res_jpg.pages[0].render_dpi is None


def test_invalid_validation_result_and_corrupt_pdf_rejection() -> None:
    """9, 10, 18: Invalid validation results and corrupt PDFs fail cleanly with no raw exceptions."""
    bad_val = DocumentValidationResult(
        is_valid=False,
        file_size_bytes=10,
        error_code=DocumentValidationErrorCode.CORRUPT_PDF,
        message="Corrupt PDF.",
    )
    res_invalid = extract_document_pages(b"anything", bad_val)
    assert res_invalid.status == PageExtractionStatus.FAILED
    assert res_invalid.error_code == PageExtractionErrorCode.INVALID_DOCUMENT
    assert res_invalid.page_count == 0
    assert res_invalid.pages == []

    # Valid-looking validation object paired with corrupt bytes
    fake_valid = DocumentValidationResult(
        is_valid=True,
        detected_format=DocumentFormat.PDF,
        detected_mime_type="application/pdf",
        file_size_bytes=20,
        page_count=1,
        message="Valid PDF.",
    )
    res_corrupt = extract_document_pages(b"%PDF-1.7\ncorrupt", fake_valid)
    assert res_corrupt.status == PageExtractionStatus.FAILED
    assert res_corrupt.error_code == PageExtractionErrorCode.PDF_EXTRACTION_FAILED
    assert "Traceback" not in res_corrupt.message


def test_rendered_dimension_and_dpi_limits_and_no_partial_success() -> None:
    """11, 12, 13, 14: DPI limits, rendered pixel limits, and failed mid-doc page return 0 pages."""
    multi_pdf = _make_pdf_bytes([(300.0, 300.0), (800.0, 800.0)])
    val = validate_document(multi_pdf, filename="mixed.pdf")

    # Excessive DPI rejected
    res_dpi = extract_document_pages(multi_pdf, val, render_dpi=600)
    assert res_dpi.status == PageExtractionStatus.FAILED
    assert res_dpi.error_code == PageExtractionErrorCode.INVALID_DPI
    assert res_dpi.pages == []

    # Second page exceeds max_image_width -> NO partial success (page 1 is NOT returned)
    res_limit = extract_document_pages(multi_pdf, val, render_dpi=150, max_image_width=1000)
    assert res_limit.status == PageExtractionStatus.FAILED
    assert res_limit.error_code == PageExtractionErrorCode.RENDER_LIMIT_EXCEEDED
    assert res_limit.page_count == 0
    assert res_limit.pages == []

    # Simulated empty/failed rendering on page 2 -> NO partial success
    fake_doc = MagicMock()
    fake_doc.is_encrypted = False
    fake_doc.needs_pass = False
    fake_doc.page_count = 2
    p1 = MagicMock()
    p1.rect = pymupdf.Rect(0, 0, 200, 200)
    pix1 = MagicMock(width=200, height=200)
    pix1.tobytes.return_value = _make_image_bytes("PNG", (200, 200))
    p1.get_pixmap.return_value = pix1
    p2 = MagicMock()
    p2.rect = pymupdf.Rect(0, 0, 200, 200)
    p2.get_pixmap.side_effect = RuntimeError("internal mupdf render crash")
    fake_doc.__getitem__.side_effect = [p1, p2]

    with patch("app.document_processing.page_extractor.pymupdf.open", return_value=fake_doc):
        res_fail = extract_document_pages(multi_pdf, val, render_dpi=150)

    assert res_fail.status == PageExtractionStatus.FAILED
    assert res_fail.error_code == PageExtractionErrorCode.PDF_EXTRACTION_FAILED
    assert res_fail.page_count == 0
    assert res_fail.pages == []
    assert "internal mupdf render crash" not in res_fail.message
    fake_doc.close.assert_called_once()  # 17: Reliable document closure even on failure


def test_determinism_no_disk_writes_and_json_serialization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """15, 16: Deterministic metadata, zero disk writes, and clean base64 JSON round-trip."""
    monkeypatch.chdir(tmp_path)
    pdf_bytes = _make_pdf_bytes([(300.0, 400.0)])
    val = validate_document(pdf_bytes, filename="det.pdf")

    r1 = extract_document_pages(pdf_bytes, val, render_dpi=150)
    r2 = extract_document_pages(pdf_bytes, val, render_dpi=150)

    assert r1.status == PageExtractionStatus.SUCCESS
    assert r1.page_count == r2.page_count
    assert r1.pages[0].width == r2.pages[0].width
    assert r1.pages[0].height == r2.pages[0].height
    assert r1.pages[0].page_index == r2.pages[0].page_index
    assert r1.pages[0].page_number == r2.pages[0].page_number

    # Confirm zero files written to working directory
    assert list(tmp_path.iterdir()) == []

    # JSON serialization round-trip with binary PNG bytes
    raw_json = r1.model_dump_json()
    parsed = json.loads(raw_json)
    assert parsed["status"] == "success"
    assert parsed["page_count"] == 1
    assert PageExtractionResult.model_validate_json(raw_json) == r1

    # Contract forbids partial pages on FAILED status
    with pytest.raises(ValidationError, match="must not return partial pages"):
        PageExtractionResult(
            status=PageExtractionStatus.FAILED,
            source_format=DocumentFormat.PDF,
            page_count=1,
            pages=[
                ExtractedPage(
                    page_index=0,
                    page_number=1,
                    image_format=DocumentFormat.PNG,
                    width=10,
                    height=10,
                    image_bytes=b"x",
                    source_format=DocumentFormat.PDF,
                    render_dpi=150,
                )
            ],
            error_code=PageExtractionErrorCode.PDF_EXTRACTION_FAILED,
            message="Bad partial failure.",
        )
