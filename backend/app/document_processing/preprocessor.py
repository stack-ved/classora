"""Deterministic in-memory image preprocessing using Pillow alone.

Prepares candidate image variants (RGB, grayscale/enhanced, optional thresholded)
for future OCR and handwriting recognition while preserving the original
ExtractedPage bytes completely untouched.

Note: Preprocessing variants are candidates for future OCR; no claim of OCR
accuracy improvement is made until OCR is implemented and empirically evaluated.
"""

import io

from PIL import Image, ImageEnhance, ImageFilter

from app.core.config import settings
from app.document_processing.models import (
    ExtractedPage,
    PageExtractionResult,
    PageExtractionStatus,
    PreprocessedPage,
    PreprocessingErrorCode,
    PreprocessingOperation,
    PreprocessingOptions,
    PreprocessingResult,
    PreprocessingStatus,
)


def _encode_png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=6)
    return buf.getvalue()


def _fail(
    error_code: PreprocessingErrorCode,
    message: str,
    *,
    options: PreprocessingOptions | None = None,
) -> PreprocessingResult:
    return PreprocessingResult(
        status=PreprocessingStatus.FAILED,
        page_count=0,
        pages=[],
        options=options,
        error_code=error_code,
        message=message,
    )


def _default_options_from_settings() -> PreprocessingOptions:
    return PreprocessingOptions(
        enable_contrast=settings.PREPROCESS_CONTRAST_FACTOR > 1.0,
        contrast_factor=settings.PREPROCESS_CONTRAST_FACTOR,
        enable_denoise=settings.PREPROCESS_ENABLE_DENOISE,
        enable_threshold=settings.PREPROCESS_ENABLE_THRESHOLD,
        threshold_value=settings.PREPROCESS_THRESHOLD_VALUE,
    )


def _preprocess_single_page(
    page: ExtractedPage,
    opts: PreprocessingOptions,
    *,
    max_width: int,
    max_height: int,
    max_pixels: int,
) -> PreprocessedPage | tuple[PreprocessingErrorCode, str]:
    rgb_img: Image.Image | None = None
    gray_img: Image.Image | None = None
    try:
        with Image.open(io.BytesIO(page.image_bytes)) as src_img:
            width, height = src_img.size
            if width <= 0 or height <= 0:
                return (
                    PreprocessingErrorCode.PREPROCESSING_FAILED,
                    f"Page {page.page_number} has invalid image dimensions.",
                )
            if width > max_width or height > max_height or (width * height) > max_pixels:
                return (
                    PreprocessingErrorCode.IMAGE_LIMIT_EXCEEDED,
                    f"Page {page.page_number} ({width}x{height}) exceeds configured image limits.",
                )

            applied: list[PreprocessingOperation] = []

            # A. RGB normalization (never mutates original page bytes)
            rgb_img = src_img.convert("RGB") if src_img.mode != "RGB" else src_img.copy()
            applied.append(PreprocessingOperation.RGB_NORMALIZE)
            rgb_bytes = _encode_png(rgb_img)

            # B. Grayscale representation
            gray_img = rgb_img.convert("L")
            applied.append(PreprocessingOperation.GRAYSCALE)

            # C. Conservative contrast enhancement
            if opts.enable_contrast and opts.contrast_factor > 1.0:
                enhanced = ImageEnhance.Contrast(gray_img).enhance(opts.contrast_factor)
                gray_img.close()
                gray_img = enhanced
                applied.append(PreprocessingOperation.CONTRAST_ENHANCE)

            # D. Optional light denoising (Pillow MedianFilter 3x3)
            if opts.enable_denoise:
                denoised = gray_img.filter(ImageFilter.MedianFilter(size=3))
                gray_img.close()
                gray_img = denoised
                applied.append(PreprocessingOperation.LIGHT_DENOISE)

            grayscale_bytes = _encode_png(gray_img)

            # E. Optional conservative binary thresholding (never the only retained variant)
            threshold_bytes: bytes | None = None
            if opts.enable_threshold:
                thresh = opts.threshold_value
                bin_img = gray_img.point(lambda p: 255 if p >= thresh else 0, mode="L")
                try:
                    threshold_bytes = _encode_png(bin_img)
                finally:
                    bin_img.close()
                applied.append(PreprocessingOperation.CONSERVATIVE_THRESHOLD)

        return PreprocessedPage(
            page_index=page.page_index,
            page_number=page.page_number,
            original_page=page,
            width=width,
            height=height,
            rgb_bytes=rgb_bytes,
            grayscale_bytes=grayscale_bytes,
            threshold_bytes=threshold_bytes,
            applied_operations=applied,
        )
    except Image.DecompressionBombError:
        return (
            PreprocessingErrorCode.IMAGE_LIMIT_EXCEEDED,
            f"Page {page.page_number} exceeds safe pixel decompression limits.",
        )
    except Exception:
        return (
            PreprocessingErrorCode.PREPROCESSING_FAILED,
            f"Failed to preprocess Page {page.page_number} image bytes.",
        )
    finally:
        if gray_img is not None:
            gray_img.close()
        if rgb_img is not None:
            rgb_img.close()


def preprocess_document_pages(
    extraction: PageExtractionResult,
    *,
    options: PreprocessingOptions | None = None,
    max_image_width: int | None = None,
    max_image_height: int | None = None,
    max_image_pixels: int | None = None,
) -> PreprocessingResult:
    """Preprocess all extracted pages in memory while preserving original ExtractedPage bytes."""
    if options is not None and not isinstance(options, PreprocessingOptions):
        return _fail(
            PreprocessingErrorCode.INVALID_OPTIONS,
            "options must be a PreprocessingOptions instance.",
        )
    opts = options if options is not None else _default_options_from_settings()

    if (
        not isinstance(extraction, PageExtractionResult)
        or extraction.status != PageExtractionStatus.SUCCESS
        or not extraction.pages
    ):
        return _fail(
            PreprocessingErrorCode.INVALID_INPUT,
            "Document pages must succeed extraction before preprocessing.",
            options=opts,
        )

    width_limit = max_image_width if max_image_width is not None else settings.MAX_IMAGE_WIDTH
    height_limit = max_image_height if max_image_height is not None else settings.MAX_IMAGE_HEIGHT
    pixel_limit = max_image_pixels if max_image_pixels is not None else settings.MAX_IMAGE_PIXELS

    processed_pages: list[PreprocessedPage] = []
    for page in extraction.pages:
        outcome = _preprocess_single_page(
            page,
            opts,
            max_width=width_limit,
            max_height=height_limit,
            max_pixels=pixel_limit,
        )
        if isinstance(outcome, tuple):
            err_code, err_msg = outcome
            return _fail(err_code, err_msg, options=opts)
        processed_pages.append(outcome)

    return PreprocessingResult(
        status=PreprocessingStatus.SUCCESS,
        page_count=len(processed_pages),
        pages=processed_pages,
        options=opts,
        message=f"Preprocessed {len(processed_pages)} page(s) in memory.",
    )
