"""Unit tests for secure in-memory PDF and image upload validation (Step 3.1)."""

import io
import json
import sys
from pathlib import Path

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
    validate_document,
)


def _make_pdf_bytes(page_count: int = 1, *, encrypt_password: str | None = None) -> bytes:
    doc = pymupdf.open()
    for i in range(page_count):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), f"Page {i + 1}: 2x + 4 = 10")
    if encrypt_password:
        data = doc.tobytes(
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            user_pw=encrypt_password,
            owner_pw=encrypt_password,
        )
    else:
        data = doc.tobytes()
    doc.close()
    return data


def _make_image_bytes(fmt: str, size: tuple[int, int] = (200, 120)) -> bytes:
    img = Image.new("RGB", size, color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def test_valid_pdf_png_and_jpeg() -> None:
    """1, 2, 3: Valid PDF, PNG, and JPEG pass validation with accurate safe metadata."""
    pdf_bytes = _make_pdf_bytes(page_count=2)
    res_pdf = validate_document(
        pdf_bytes, filename="exam_sheet.pdf", content_type="application/pdf"
    )
    assert res_pdf.is_valid is True
    assert res_pdf.detected_format == DocumentFormat.PDF
    assert res_pdf.detected_mime_type == "application/pdf"
    assert res_pdf.page_count == 2
    assert res_pdf.file_size_bytes == len(pdf_bytes)
    assert res_pdf.error_code is None

    png_bytes = _make_image_bytes("PNG", (320, 240))
    res_png = validate_document(png_bytes, filename="answer.png", content_type="image/png")
    assert res_png.is_valid is True
    assert res_png.detected_format == DocumentFormat.PNG
    assert res_png.detected_mime_type == "image/png"
    assert res_png.image_width == 320
    assert res_png.image_height == 240
    assert res_png.page_count is None

    jpg_bytes = _make_image_bytes("JPEG", (400, 300))
    res_jpg = validate_document(jpg_bytes, filename="answer.jpg", content_type="image/jpeg")
    assert res_jpg.is_valid is True
    assert res_jpg.detected_format == DocumentFormat.JPEG
    assert res_jpg.detected_mime_type == "image/jpeg"
    assert res_jpg.image_width == 400
    assert res_jpg.image_height == 300


def test_empty_file_and_unsupported_formats() -> None:
    """4, 5: Empty files and unsupported formats (text, executable, script) are rejected cleanly."""
    res_empty = validate_document(b"", filename="empty.pdf", content_type="application/pdf")
    assert res_empty.is_valid is False
    assert res_empty.error_code == DocumentValidationErrorCode.EMPTY_FILE
    assert res_empty.detected_format is None

    res_txt = validate_document(b"hello world", filename="notes.txt", content_type="text/plain")
    assert res_txt.is_valid is False
    assert res_txt.error_code == DocumentValidationErrorCode.UNSUPPORTED_FORMAT

    res_exe = validate_document(b"MZ\x90\x00fake_pe_binary", filename="payload.exe")
    assert res_exe.is_valid is False
    assert res_exe.error_code == DocumentValidationErrorCode.UNSUPPORTED_FORMAT

    # GIF (static frame) is now explicitly supported
    gif_bytes = _make_image_bytes("GIF", (50, 50))
    res_gif = validate_document(gif_bytes, filename="sheet.gif", content_type="image/gif")
    assert res_gif.is_valid is True
    assert res_gif.detected_format == DocumentFormat.GIF


def test_extension_and_mime_mismatch() -> None:
    """6: Spoofed extension or MIME type mismatched with magic bytes is rejected."""
    png_bytes = _make_image_bytes("PNG", (100, 100))

    res_ext = validate_document(png_bytes, filename="spoofed.pdf")
    assert res_ext.is_valid is False
    assert res_ext.error_code == DocumentValidationErrorCode.EXTENSION_MISMATCH
    assert res_ext.detected_format is None

    res_mime = validate_document(png_bytes, filename="real.png", content_type="application/pdf")
    assert res_mime.is_valid is False
    assert res_mime.error_code == DocumentValidationErrorCode.MIME_MISMATCH
    assert res_mime.detected_format is None


def test_corrupt_pdf_and_corrupt_images() -> None:
    """7, 8: Corrupt/truncated PDFs, PNGs, and JPEGs are rejected without raw tracebacks."""
    corrupt_pdf = b"%PDF-1.7\nthis is not a real pdf body %%EOF"
    res_pdf = validate_document(corrupt_pdf, filename="broken.pdf", content_type="application/pdf")
    assert res_pdf.is_valid is False
    assert res_pdf.error_code == DocumentValidationErrorCode.CORRUPT_PDF
    assert "Traceback" not in res_pdf.message

    corrupt_png = b"\x89PNG\r\n\x1a\n" + b"corrupt-png-bytes"
    res_png = validate_document(corrupt_png, filename="broken.png", content_type="image/png")
    assert res_png.is_valid is False
    assert res_png.error_code == DocumentValidationErrorCode.CORRUPT_IMAGE
    assert "Traceback" not in res_png.message

    # Truncated JPEG
    valid_jpg = _make_image_bytes("JPEG", (120, 120))
    truncated_jpg = valid_jpg[: len(valid_jpg) // 3]
    res_jpg = validate_document(truncated_jpg, filename="trunc.jpeg", content_type="image/jpeg")
    assert res_jpg.is_valid is False
    assert res_jpg.error_code == DocumentValidationErrorCode.CORRUPT_IMAGE


def test_oversized_file_and_pdf_limits() -> None:
    """9, 10, 11, 12: Oversized file, too many PDF pages, empty PDF, and encrypted PDF rejected."""
    png_bytes = _make_image_bytes("PNG", (100, 100))
    res_big = validate_document(png_bytes, max_file_size_bytes=50)
    assert res_big.is_valid is False
    assert res_big.error_code == DocumentValidationErrorCode.FILE_TOO_LARGE

    many_pages_pdf = _make_pdf_bytes(page_count=5)
    res_pages = validate_document(many_pages_pdf, max_pdf_pages=3)
    assert res_pages.is_valid is False
    assert res_pages.error_code == DocumentValidationErrorCode.TOO_MANY_PAGES

    # Empty PDF (0 pages): minimal syntactically valid PDF with /Count 0
    empty_pdf = (
        b"%PDF-1.4\n"
        b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\n"
        b"xref\n0 3\n0000000000 65535 f \n0000000009 00000 n \n0000000054 00000 n \n"
        b"trailer<</Size 3/Root 1 0 R>>\nstartxref\n103\n%%EOF"
    )
    res_empty_pdf = validate_document(empty_pdf, filename="zero_pages.pdf")
    assert res_empty_pdf.is_valid is False
    assert res_empty_pdf.error_code in (
        DocumentValidationErrorCode.EMPTY_PDF,
        DocumentValidationErrorCode.CORRUPT_PDF,
    )

    encrypted_pdf = _make_pdf_bytes(page_count=1, encrypt_password="secret-password")
    res_enc = validate_document(encrypted_pdf, filename="locked.pdf")
    assert res_enc.is_valid is False
    assert res_enc.error_code == DocumentValidationErrorCode.ENCRYPTED_PDF
    assert "secret-password" not in res_enc.message


def test_excessive_image_dimensions_and_pixel_limit() -> None:
    """13: Images exceeding width, height, or total pixel bounds are rejected."""
    img_bytes = _make_image_bytes("PNG", (500, 400))

    res_w = validate_document(img_bytes, max_image_width=300)
    assert res_w.is_valid is False
    assert res_w.error_code == DocumentValidationErrorCode.IMAGE_DIMENSIONS_EXCEEDED

    res_h = validate_document(img_bytes, max_image_height=300)
    assert res_h.is_valid is False
    assert res_h.error_code == DocumentValidationErrorCode.IMAGE_DIMENSIONS_EXCEEDED

    res_px = validate_document(img_bytes, max_image_pixels=100_000)
    assert res_px.is_valid is False
    assert res_px.error_code == DocumentValidationErrorCode.IMAGE_DIMENSIONS_EXCEEDED


def test_malformed_metadata_non_bytes_no_leakage_and_determinism() -> None:
    """14, 15, 16: Malformed metadata/inputs fail safely, deterministically, and serialize cleanly."""
    png_bytes = _make_image_bytes("PNG", (80, 60))

    # Blank filename / content_type / non-bytes input
    assert validate_document(png_bytes, filename="   ").error_code == DocumentValidationErrorCode.INVALID_INPUT
    assert validate_document(png_bytes, content_type="   ").error_code == DocumentValidationErrorCode.INVALID_INPUT
    assert validate_document("not-bytes").error_code == DocumentValidationErrorCode.INVALID_INPUT  # type: ignore[arg-type]

    # Unsupported extension with path traversal attempt must not echo filesystem path
    res_path = validate_document(png_bytes, filename="C:\\Users\\secret\\evil.exe")
    assert res_path.is_valid is False
    assert res_path.error_code == DocumentValidationErrorCode.UNSUPPORTED_FORMAT
    assert "C:\\Users" not in res_path.message
    assert "evil.exe" not in res_path.message

    # Deterministic results + JSON round-trip
    r1 = validate_document(png_bytes, filename="sheet.png", content_type="image/png")
    r2 = validate_document(png_bytes, filename="sheet.png", content_type="image/png")
    assert r1 == r2
    raw_json = r1.model_dump_json()
    assert json.loads(raw_json)["detected_format"] == "png"
    assert DocumentValidationResult.model_validate_json(raw_json) == r1

    # Contract prevents leaking metadata on rejected result
    with pytest.raises(ValidationError, match="must not include detected format"):
        DocumentValidationResult(
            is_valid=False,
            detected_format=DocumentFormat.PDF,
            file_size_bytes=100,
            error_code=DocumentValidationErrorCode.CORRUPT_PDF,
            message="Bad rejected state.",
        )
