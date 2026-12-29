"""Unit tests for deterministic in-memory Pillow image preprocessing (Step 3.3)."""

import io
import json
import sys
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError

# Ensure backend root is on sys.path regardless of execution working directory
backend_dir = Path(__file__).resolve().parent.parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.document_processing import (
    DocumentFormat,
    ExtractedPage,
    PageExtractionResult,
    PageExtractionStatus,
    PreprocessingErrorCode,
    PreprocessingOperation,
    PreprocessingOptions,
    PreprocessingResult,
    PreprocessingStatus,
    preprocess_document_pages,
)


def _make_rgb_png(size: tuple[int, int] = (120, 80)) -> bytes:
    img = Image.new("RGB", size, color=(240, 240, 240))
    # Draw a dark horizontal line to exercise contrast/denoise/threshold
    for x in range(10, size[0] - 10):
        img.putpixel((x, size[1] // 2), (40, 40, 40))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_extraction(pages: list[ExtractedPage]) -> PageExtractionResult:
    return PageExtractionResult(
        status=PageExtractionStatus.SUCCESS,
        source_format=pages[0].source_format,
        page_count=len(pages),
        pages=pages,
        message="Extracted.",
    )


def test_rgb_grayscale_contrast_and_original_preservation() -> None:
    """1, 2, 3, 6, 7: RGB, grayscale, conservative contrast, and untouched original bytes."""
    orig_bytes = _make_rgb_png((140, 90))
    orig_page = ExtractedPage(
        page_index=0,
        page_number=1,
        image_format=DocumentFormat.PNG,
        width=140,
        height=90,
        image_bytes=orig_bytes,
        source_format=DocumentFormat.PNG,
        render_dpi=None,
    )
    res = preprocess_document_pages(_make_extraction([orig_page]))

    assert res.status == PreprocessingStatus.SUCCESS
    assert res.page_count == 1
    p = res.pages[0]
    assert p.page_index == 0
    assert p.page_number == 1
    assert p.width == 140
    assert p.height == 90
    # Original page bytes preserved bit-for-bit
    assert p.original_page.image_bytes == orig_bytes
    assert orig_page.image_bytes == orig_bytes
    assert p.threshold_bytes is None
    assert p.applied_operations == [
        PreprocessingOperation.RGB_NORMALIZE,
        PreprocessingOperation.GRAYSCALE,
        PreprocessingOperation.CONTRAST_ENHANCE,
    ]
    with Image.open(io.BytesIO(p.rgb_bytes)) as rgb_im:
        assert rgb_im.mode == "RGB"
        assert rgb_im.size == (140, 90)
    with Image.open(io.BytesIO(p.grayscale_bytes)) as gray_im:
        assert gray_im.mode == "L"
        assert gray_im.size == (140, 90)


def test_optional_denoise_and_thresholding() -> None:
    """4, 5, 16: Optional light denoising and conservative thresholding retain RGB & grayscale."""
    orig_bytes = _make_rgb_png((100, 60))
    orig_page = ExtractedPage(
        page_index=0,
        page_number=1,
        image_format=DocumentFormat.PNG,
        width=100,
        height=60,
        image_bytes=orig_bytes,
        source_format=DocumentFormat.PNG,
    )
    opts = PreprocessingOptions(
        enable_contrast=True,
        contrast_factor=1.2,
        enable_denoise=True,
        enable_threshold=True,
        threshold_value=180,
    )
    res = preprocess_document_pages(_make_extraction([orig_page]), options=opts)

    assert res.status == PreprocessingStatus.SUCCESS
    p = res.pages[0]
    assert p.applied_operations == [
        PreprocessingOperation.RGB_NORMALIZE,
        PreprocessingOperation.GRAYSCALE,
        PreprocessingOperation.CONTRAST_ENHANCE,
        PreprocessingOperation.LIGHT_DENOISE,
        PreprocessingOperation.CONSERVATIVE_THRESHOLD,
    ]
    assert p.threshold_bytes is not None
    assert p.original_page.image_bytes == orig_bytes
    with Image.open(io.BytesIO(p.threshold_bytes)) as bin_im:
        assert bin_im.mode == "L"
        unique_pixels = set(bin_im.get_flattened_data())
        assert unique_pixels.issubset({0, 255})


def test_multi_page_processing_and_all_or_nothing_failure() -> None:
    """8, 9, 12, 15: Multi-page ordering preserved; corrupt page 2 fails all-or-nothing safely."""
    p0 = ExtractedPage(
        page_index=0,
        page_number=1,
        image_format=DocumentFormat.PNG,
        width=100,
        height=80,
        image_bytes=_make_rgb_png((100, 80)),
        source_format=DocumentFormat.PDF,
        render_dpi=150,
    )
    p1 = ExtractedPage(
        page_index=1,
        page_number=2,
        image_format=DocumentFormat.PNG,
        width=120,
        height=90,
        image_bytes=_make_rgb_png((120, 90)),
        source_format=DocumentFormat.PDF,
        render_dpi=150,
    )
    res_ok = preprocess_document_pages(_make_extraction([p0, p1]))
    assert res_ok.status == PreprocessingStatus.SUCCESS
    assert res_ok.page_count == 2
    assert [p.page_index for p in res_ok.pages] == [0, 1]
    assert [p.page_number for p in res_ok.pages] == [1, 2]

    # Corrupt second page -> FAILED with 0 pages (no partial success, no raw traceback)
    p1_corrupt = ExtractedPage(
        page_index=1,
        page_number=2,
        image_format=DocumentFormat.PNG,
        width=120,
        height=90,
        image_bytes=b"not-a-valid-png",
        source_format=DocumentFormat.PDF,
        render_dpi=150,
    )
    res_fail = preprocess_document_pages(_make_extraction([p0, p1_corrupt]))
    assert res_fail.status == PreprocessingStatus.FAILED
    assert res_fail.error_code == PreprocessingErrorCode.PREPROCESSING_FAILED
    assert res_fail.page_count == 0
    assert res_fail.pages == []
    assert "Traceback" not in res_fail.message


def test_oversized_image_invalid_inputs_and_options() -> None:
    """10, 16: Oversized image limits, invalid extraction input, and invalid options rejected."""
    p0 = ExtractedPage(
        page_index=0,
        page_number=1,
        image_format=DocumentFormat.PNG,
        width=200,
        height=150,
        image_bytes=_make_rgb_png((200, 150)),
        source_format=DocumentFormat.PNG,
    )
    res_big = preprocess_document_pages(_make_extraction([p0]), max_image_width=100)
    assert res_big.status == PreprocessingStatus.FAILED
    assert res_big.error_code == PreprocessingErrorCode.IMAGE_LIMIT_EXCEEDED
    assert res_big.pages == []

    res_bad_input = preprocess_document_pages(None)  # type: ignore[arg-type]
    assert res_bad_input.status == PreprocessingStatus.FAILED
    assert res_bad_input.error_code == PreprocessingErrorCode.INVALID_INPUT

    res_bad_opts = preprocess_document_pages(_make_extraction([p0]), options="bad")  # type: ignore[arg-type]
    assert res_bad_opts.status == PreprocessingStatus.FAILED
    assert res_bad_opts.error_code == PreprocessingErrorCode.INVALID_OPTIONS

    with pytest.raises(ValidationError):
        PreprocessingOptions(contrast_factor=5.0)


def test_determinism_json_serialization_and_no_disk_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """11, 13, 14: Identical inputs yield identical outputs, valid JSON, and zero disk writes."""
    monkeypatch.chdir(tmp_path)
    p0 = ExtractedPage(
        page_index=0,
        page_number=1,
        image_format=DocumentFormat.PNG,
        width=90,
        height=70,
        image_bytes=_make_rgb_png((90, 70)),
        source_format=DocumentFormat.PNG,
    )
    ext = _make_extraction([p0])
    opts = PreprocessingOptions(enable_contrast=True, enable_denoise=True, enable_threshold=True)

    r1 = preprocess_document_pages(ext, options=opts)
    r2 = preprocess_document_pages(ext, options=opts)
    assert r1 == r2
    assert r1.pages[0].rgb_bytes == r2.pages[0].rgb_bytes
    assert r1.pages[0].grayscale_bytes == r2.pages[0].grayscale_bytes
    assert r1.pages[0].threshold_bytes == r2.pages[0].threshold_bytes

    # Zero disk writes
    assert list(tmp_path.iterdir()) == []

    # JSON round-trip
    raw_json = r1.model_dump_json()
    assert json.loads(raw_json)["status"] == "success"
    assert PreprocessingResult.model_validate_json(raw_json) == r1
