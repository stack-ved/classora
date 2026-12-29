"""Unit tests for deterministic Pillow-only document visual-quality assessment (Step 3.4)."""

import io
import json
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFilter
from pydantic import ValidationError

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.core.config import Settings
from app.document_processing import (
    DocumentFormat,
    DocumentQualityAssessmentResult,
    DocumentQualityStatus,
    ExtractedPage,
    PageExtractionErrorCode,
    PageExtractionResult,
    PageExtractionStatus,
    PageQualityAssessment,
    PageQualityMetrics,
    QualityIssue,
    QualityIssueCode,
    assess_document_quality,
    preprocess_document_pages,
)


def _encode_png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_good_page_bytes(size: tuple[int, int] = (200, 200)) -> bytes:
    """Crisp white page with clear dark horizontal/vertical strokes (~10% ink)."""
    img = Image.new("RGB", size, color=(248, 248, 248))
    draw = ImageDraw.Draw(img)
    for y in range(20, size[1] - 20, 18):
        draw.line([(20, y), (size[0] - 20, y)], fill=(20, 20, 20), width=2)
    for x in range(30, size[0] - 30, 40):
        draw.line([(x, 20), (x, size[1] - 20)], fill=(20, 20, 20), width=1)
    return _encode_png(img)


def _make_blank_page_bytes(size: tuple[int, int] = (200, 200)) -> bytes:
    img = Image.new("RGB", size, color=(255, 255, 255))
    return _encode_png(img)


def _make_low_contrast_page_bytes(size: tuple[int, int] = (200, 200)) -> bytes:
    img = Image.new("RGB", size, color=(190, 190, 190))
    draw = ImageDraw.Draw(img)
    for y in range(20, size[1] - 20, 20):
        draw.line([(20, y), (size[0] - 20, y)], fill=(160, 160, 160), width=2)
    return _encode_png(img)


def _make_dark_page_bytes(size: tuple[int, int] = (200, 200)) -> bytes:
    img = Image.new("RGB", size, color=(25, 25, 25))
    draw = ImageDraw.Draw(img)
    for y in range(20, size[1] - 20, 20):
        draw.line([(20, y), (size[0] - 20, y)], fill=(55, 55, 55), width=2)
    return _encode_png(img)


def _make_bright_washed_page_bytes(size: tuple[int, int] = (200, 200)) -> bytes:
    img = Image.new("RGB", size, color=(254, 254, 254))
    draw = ImageDraw.Draw(img)
    # Very sparse dark marks so it's not blank, yet mean brightness > 248
    for y in range(20, 40, 6):
        draw.line([(20, y), (100, y)], fill=(190, 190, 190), width=2)
    return _encode_png(img)


def _make_blurred_page_bytes(size: tuple[int, int] = (200, 200)) -> bytes:
    img = Image.new("RGB", size, color=(240, 240, 240))
    draw = ImageDraw.Draw(img)
    # Thick blocks heavily blurred so content signal remains > 0.5% while edges are very soft
    draw.rectangle([(40, 40), (160, 160)], fill=(120, 120, 120))
    blurred = img.filter(ImageFilter.GaussianBlur(radius=14))
    return _encode_png(blurred)


def _wrap_pages(byte_list: list[bytes]) -> PageExtractionResult:
    pages = []
    for idx, data in enumerate(byte_list):
        with Image.open(io.BytesIO(data)) as im:
            w, h = im.size
        pages.append(
            ExtractedPage(
                page_index=idx,
                page_number=idx + 1,
                image_format=DocumentFormat.PNG,
                width=w,
                height=h,
                image_bytes=data,
                source_format=DocumentFormat.PDF if len(byte_list) > 1 else DocumentFormat.PNG,
                render_dpi=150 if len(byte_list) > 1 else None,
            )
        )
    return PageExtractionResult(
        status=PageExtractionStatus.SUCCESS,
        source_format=pages[0].source_format,
        page_count=len(pages),
        pages=pages,
        message="Extracted.",
    )


def test_good_blank_low_contrast_dark_bright_and_blurred_pages() -> None:
    """1–6, 14: Detect good quality and each individual visual quality issue accurately."""
    # 1. Good synthetic page (via PreprocessingResult)
    good_prep = preprocess_document_pages(_wrap_pages([_make_good_page_bytes()]))
    res_good = assess_document_quality(good_prep)
    assert res_good.status == DocumentQualityStatus.GOOD
    assert res_good.is_heuristic is True
    assert res_good.problematic_page_numbers == []
    assert res_good.warnings == []

    # 2. Nearly blank white page
    res_blank = assess_document_quality(_wrap_pages([_make_blank_page_bytes()]))
    assert res_blank.status == DocumentQualityStatus.POOR
    assert any(i.code == QualityIssueCode.BLANK_OR_NEARLY_BLANK for i in res_blank.pages[0].issues)
    assert len(res_blank.warnings) >= 1 and len(res_blank.recommendations) >= 1

    # 3. Low-contrast page
    res_low = assess_document_quality(_wrap_pages([_make_low_contrast_page_bytes()]))
    assert res_low.status == DocumentQualityStatus.POOR
    assert any(i.code == QualityIssueCode.LOW_CONTRAST for i in res_low.pages[0].issues)

    # 4. Very dark page
    res_dark = assess_document_quality(_wrap_pages([_make_dark_page_bytes()]))
    assert res_dark.status == DocumentQualityStatus.POOR
    assert any(i.code == QualityIssueCode.TOO_DARK for i in res_dark.pages[0].issues)

    # 5. Very bright / washed-out page
    res_bright = assess_document_quality(_wrap_pages([_make_bright_washed_page_bytes()]))
    assert res_bright.status in (DocumentQualityStatus.ACCEPTABLE, DocumentQualityStatus.POOR)
    assert any(i.code == QualityIssueCode.TOO_BRIGHT for i in res_bright.pages[0].issues)

    # 6. Potentially blurred page
    res_blur = assess_document_quality(_wrap_pages([_make_blurred_page_bytes()]))
    assert res_blur.status in (DocumentQualityStatus.ACCEPTABLE, DocumentQualityStatus.POOR)
    assert any(i.code == QualityIssueCode.POTENTIALLY_BLURRY for i in res_blur.pages[0].issues)


def test_multi_page_mixed_quality_ordering_and_overall_status() -> None:
    """7, 8, 13: Multi-page mixed quality preserves indices/numbers and flags problematic pages."""
    ext = _wrap_pages([_make_good_page_bytes(), _make_dark_page_bytes(), _make_good_page_bytes()])
    res = assess_document_quality(ext)

    assert res.status == DocumentQualityStatus.POOR
    assert res.page_count == 3
    assert [p.page_index for p in res.pages] == [0, 1, 2]
    assert [p.page_number for p in res.pages] == [1, 2, 3]
    assert res.pages[0].status == DocumentQualityStatus.GOOD
    assert res.pages[1].status == DocumentQualityStatus.POOR
    assert res.pages[2].status == DocumentQualityStatus.GOOD
    assert res.problematic_page_numbers == [2]


def test_corrupt_oversized_and_empty_inputs_fail_safely() -> None:
    """10, 11, 12, 19: Technical failures return FAILED cleanly with zero raw tracebacks."""
    # Empty / failed extraction
    failed_ext = PageExtractionResult(
        status=PageExtractionStatus.FAILED,
        page_count=0,
        pages=[],
        error_code=PageExtractionErrorCode.INVALID_DOCUMENT,
        message="No pages.",
    )
    res_empty = assess_document_quality(failed_ext)
    assert res_empty.status == DocumentQualityStatus.FAILED
    assert res_empty.error_code == "invalid_input"
    assert res_empty.pages == []

    # Invalid type
    res_type = assess_document_quality("not-a-doc")  # type: ignore[arg-type]
    assert res_type.status == DocumentQualityStatus.FAILED
    assert res_type.error_code == "invalid_input"

    # Corrupt image bytes
    corrupt_page = ExtractedPage(
        page_index=0,
        page_number=1,
        image_format=DocumentFormat.PNG,
        width=100,
        height=100,
        image_bytes=b"corrupt-png-bytes",
        source_format=DocumentFormat.PNG,
    )
    corrupt_ext = PageExtractionResult(
        status=PageExtractionStatus.SUCCESS,
        source_format=DocumentFormat.PNG,
        page_count=1,
        pages=[corrupt_page],
        message="ok",
    )
    res_corrupt = assess_document_quality(corrupt_ext)
    assert res_corrupt.status == DocumentQualityStatus.FAILED
    assert res_corrupt.error_code == "corrupt_image"
    assert "Traceback" not in res_corrupt.message

    # Oversized image limit
    res_big = assess_document_quality(_wrap_pages([_make_good_page_bytes()]), max_image_width=100)
    assert res_big.status == DocumentQualityStatus.FAILED
    assert res_big.error_code == "image_limit_exceeded"


def test_determinism_preservation_serialization_no_disk_writes_and_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """9, 15, 16, 17, 18, 20: Determinism, byte preservation, JSON, no disk writes, config bounds."""
    monkeypatch.chdir(tmp_path)
    orig_bytes = _make_good_page_bytes()
    ext = _wrap_pages([orig_bytes])
    prep = preprocess_document_pages(ext)
    orig_gray = prep.pages[0].grayscale_bytes

    r1 = assess_document_quality(prep)
    r2 = assess_document_quality(prep)
    assert r1 == r2
    assert ext.pages[0].image_bytes == orig_bytes
    assert prep.pages[0].grayscale_bytes == orig_gray
    assert list(tmp_path.iterdir()) == []

    # JSON roundtrip
    raw_json = r1.model_dump_json()
    assert json.loads(raw_json)["status"] == "good"
    assert DocumentQualityAssessmentResult.model_validate_json(raw_json) == r1

    # Strict model validation: GOOD page cannot have issues
    with pytest.raises(ValidationError, match="cannot be 'good' when quality issues"):
        PageQualityAssessment(
            page_index=0,
            page_number=1,
            status=DocumentQualityStatus.GOOD,
            metrics=PageQualityMetrics(
                mean_brightness=200.0,
                contrast_std=40.0,
                edge_intensity=20.0,
                near_white_ratio=0.8,
                near_black_ratio=0.1,
                content_signal_ratio=0.1,
            ),
            issues=[
                QualityIssue(
                    code=QualityIssueCode.TOO_DARK,
                    explanation="Dark.",
                    recommendation="Brighten.",
                )
            ],
        )

    # Config validation rejects out-of-range quality thresholds
    with pytest.raises(ValidationError):
        Settings(_env_file=None, QUALITY_MIN_BRIGHTNESS=200.0)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, QUALITY_MIN_CONTENT_RATIO=0.9)
