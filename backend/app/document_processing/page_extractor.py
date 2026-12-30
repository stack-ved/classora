"""In-memory PDF page rendering and PNG/JPEG single-page preparation.

Operates strictly on documents that have already passed Step 3.1 validation.
Never writes extracted images to disk, never logs document contents, and
enforces strict DPI and rendered pixel bounds before allocating image buffers.
"""

import io
import math

import pymupdf
from PIL import Image, ImageOps

from app.core.config import settings
from app.document_processing.models import (
    DocumentFormat,
    DocumentValidationResult,
    ExtractedPage,
    PageExtractionErrorCode,
    PageExtractionResult,
    PageExtractionStatus,
)

_MIN_RENDER_DPI = 72


def _fail(
    error_code: PageExtractionErrorCode,
    message: str,
    *,
    source_format: DocumentFormat | None = None,
) -> PageExtractionResult:
    return PageExtractionResult(
        status=PageExtractionStatus.FAILED,
        source_format=source_format,
        page_count=0,
        pages=[],
        error_code=error_code,
        message=message,
    )


def _extract_pdf_pages(
    raw_bytes: bytes,
    *,
    dpi: int,
    max_pdf_pages: int,
    max_width: int,
    max_height: int,
    max_pixels: int,
) -> PageExtractionResult:
    doc: pymupdf.Document | None = None
    try:
        doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
    except Exception:
        return _fail(
            PageExtractionErrorCode.PDF_EXTRACTION_FAILED,
            "Failed to open PDF for page extraction.",
            source_format=DocumentFormat.PDF,
        )

    try:
        if doc.is_encrypted or doc.needs_pass:
            return _fail(
                PageExtractionErrorCode.PDF_EXTRACTION_FAILED,
                "Encrypted PDF documents cannot be rendered.",
                source_format=DocumentFormat.PDF,
            )

        total_pages = doc.page_count
        if total_pages <= 0:
            return _fail(
                PageExtractionErrorCode.PDF_EXTRACTION_FAILED,
                "PDF document contains no renderable pages.",
                source_format=DocumentFormat.PDF,
            )

        if total_pages > max_pdf_pages:
            return _fail(
                PageExtractionErrorCode.RENDER_LIMIT_EXCEEDED,
                f"PDF page count ({total_pages}) exceeds maximum limit of {max_pdf_pages}.",
                source_format=DocumentFormat.PDF,
            )

        scale = dpi / 72.0
        matrix = pymupdf.Matrix(scale, scale)
        extracted_pages: list[ExtractedPage] = []

        for page_index in range(total_pages):
            page = doc[page_index]
            rect = page.rect
            if rect is None or rect.width <= 0 or rect.height <= 0:
                return _fail(
                    PageExtractionErrorCode.PDF_EXTRACTION_FAILED,
                    f"Page {page_index + 1} has invalid dimensions and could not be rendered.",
                    source_format=DocumentFormat.PDF,
                )

            est_width = math.ceil(rect.width * scale)
            est_height = math.ceil(rect.height * scale)
            if (
                est_width > max_width
                or est_height > max_height
                or (est_width * est_height) > max_pixels
            ):
                return _fail(
                    PageExtractionErrorCode.RENDER_LIMIT_EXCEEDED,
                    (
                        f"Page {page_index + 1} at {dpi} DPI ({est_width}x{est_height}) "
                        "exceeds configured rendering dimension or pixel limits."
                    ),
                    source_format=DocumentFormat.PDF,
                )

            pix = page.get_pixmap(matrix=matrix, colorspace=pymupdf.csRGB, alpha=False)
            try:
                width, height = pix.width, pix.height
                if width <= 0 or height <= 0:
                    return _fail(
                        PageExtractionErrorCode.PDF_EXTRACTION_FAILED,
                        f"Rendered page {page_index + 1} produced an empty image.",
                        source_format=DocumentFormat.PDF,
                    )
                if width > max_width or height > max_height or (width * height) > max_pixels:
                    return _fail(
                        PageExtractionErrorCode.RENDER_LIMIT_EXCEEDED,
                        f"Rendered page {page_index + 1} ({width}x{height}) exceeds allowed limits.",
                        source_format=DocumentFormat.PDF,
                    )
                png_bytes = pix.tobytes("png")
            finally:
                del pix

            if not png_bytes:
                return _fail(
                    PageExtractionErrorCode.PDF_EXTRACTION_FAILED,
                    f"Page {page_index + 1} rendered empty image bytes.",
                    source_format=DocumentFormat.PDF,
                )

            extracted_pages.append(
                ExtractedPage(
                    page_index=page_index,
                    page_number=page_index + 1,
                    image_format=DocumentFormat.PNG,
                    width=width,
                    height=height,
                    image_bytes=png_bytes,
                    source_format=DocumentFormat.PDF,
                    render_dpi=dpi,
                )
            )

        return PageExtractionResult(
            status=PageExtractionStatus.SUCCESS,
            source_format=DocumentFormat.PDF,
            page_count=len(extracted_pages),
            pages=extracted_pages,
            message=f"Extracted {len(extracted_pages)} PDF page(s) at {dpi} DPI.",
        )
    except Exception:
        return _fail(
            PageExtractionErrorCode.PDF_EXTRACTION_FAILED,
            "An error occurred while rendering PDF pages.",
            source_format=DocumentFormat.PDF,
        )
    finally:
        if doc is not None:
            doc.close()


def _prepare_single_image(
    raw_bytes: bytes,
    source_format: DocumentFormat,
    *,
    max_width: int,
    max_height: int,
    max_pixels: int,
    max_pages: int = 20,
) -> PageExtractionResult:
    extracted_pages: list[ExtractedPage] = []
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            # Handle multi-frame TIFFs (extract each page) vs GIF (extract first static frame)
            n_frames = getattr(img, "n_frames", 1)
            frame_count = n_frames if source_format == DocumentFormat.TIFF else 1
            if frame_count > max_pages:
                return _fail(
                    PageExtractionErrorCode.RENDER_LIMIT_EXCEEDED,
                    f"Image frame count ({frame_count}) exceeds maximum limit of {max_pages}.",
                    source_format=source_format,
                )

            for frame_idx in range(frame_count):
                if frame_count > 1:
                    img.seek(frame_idx)
                elif source_format == DocumentFormat.GIF and n_frames > 1:
                    img.seek(0)

                # Apply EXIF orientation tag if present (e.g. phone photos)
                exif = img.getexif() if hasattr(img, "getexif") else None
                orientation = exif.get(274, 1) if exif else 1
                needs_transpose = orientation not in (None, 1)
                working = ImageOps.exif_transpose(img) if needs_transpose else img

                try:
                    width, height = working.size
                    if width <= 0 or height <= 0:
                        return _fail(
                            PageExtractionErrorCode.IMAGE_PREPARATION_FAILED,
                            "Image has invalid dimensions.",
                            source_format=source_format,
                        )
                    if width > max_width or height > max_height or (width * height) > max_pixels:
                        return _fail(
                            PageExtractionErrorCode.RENDER_LIMIT_EXCEEDED,
                            f"Image dimensions ({width}x{height}) exceed allowed limits.",
                            source_format=source_format,
                        )

                    # Preserve exact bytes for upright RGB PNG/JPEG; safely convert all other formats
                    # (WEBP, BMP, TIFF, GIF, HEIC, or EXIF-rotated/non-RGB) into lossless RGB PNG.
                    if (
                        frame_count == 1
                        and not needs_transpose
                        and source_format in (DocumentFormat.PNG, DocumentFormat.JPEG)
                        and working.mode == "RGB"
                    ):
                        out_bytes = raw_bytes
                        out_format = source_format
                    else:
                        rgb_img = working.convert("RGB")
                        try:
                            buf = io.BytesIO()
                            if (
                                source_format == DocumentFormat.JPEG
                                and frame_count == 1
                                and not needs_transpose
                            ):
                                rgb_img.save(buf, format="JPEG", quality=95)
                                out_format = DocumentFormat.JPEG
                            else:
                                rgb_img.save(buf, format="PNG")
                                out_format = DocumentFormat.PNG
                            out_bytes = buf.getvalue()
                        finally:
                            rgb_img.close()
                finally:
                    if needs_transpose and working is not img:
                        working.close()

                extracted_pages.append(
                    ExtractedPage(
                        page_index=frame_idx,
                        page_number=frame_idx + 1,
                        image_format=out_format,
                        width=width,
                        height=height,
                        image_bytes=out_bytes,
                        source_format=source_format,
                        render_dpi=None,
                    )
                )
    except Image.DecompressionBombError:
        return _fail(
            PageExtractionErrorCode.RENDER_LIMIT_EXCEEDED,
            "Image exceeds safe pixel decompression limits.",
            source_format=source_format,
        )
    except Exception:
        return _fail(
            PageExtractionErrorCode.IMAGE_PREPARATION_FAILED,
            "Failed to prepare image in memory.",
            source_format=source_format,
        )

    return PageExtractionResult(
        status=PageExtractionStatus.SUCCESS,
        source_format=source_format,
        page_count=len(extracted_pages),
        pages=extracted_pages,
        message=(
            f"Prepared {len(extracted_pages)}-page {source_format.value.upper()} image."
            if len(extracted_pages) > 1
            else f"Prepared single-page {source_format.value.upper()} image ({extracted_pages[0].width}x{extracted_pages[0].height})."
        ),
    )


def extract_document_pages(
    content: bytes,
    validation: DocumentValidationResult,
    *,
    render_dpi: int | None = None,
    max_pdf_pages: int | None = None,
    max_image_width: int | None = None,
    max_image_height: int | None = None,
    max_image_pixels: int | None = None,
) -> PageExtractionResult:
    """Extract ordered RGB page images from a validated PDF, PNG, or JPEG strictly in memory."""
    if not isinstance(validation, DocumentValidationResult) or not validation.is_valid:
        return _fail(
            PageExtractionErrorCode.INVALID_DOCUMENT,
            "Document must pass upload validation before page extraction.",
        )

    if validation.detected_format is None:
        return _fail(
            PageExtractionErrorCode.INVALID_DOCUMENT,
            "Validated document is missing a detected format.",
        )

    if not isinstance(content, (bytes, bytearray)) or len(content) == 0:
        return _fail(
            PageExtractionErrorCode.INVALID_DOCUMENT,
            "Document bytes must be non-empty.",
            source_format=validation.detected_format,
        )

    raw_bytes = bytes(content)
    width_limit = max_image_width if max_image_width is not None else settings.MAX_IMAGE_WIDTH
    height_limit = max_image_height if max_image_height is not None else settings.MAX_IMAGE_HEIGHT
    pixel_limit = max_image_pixels if max_image_pixels is not None else settings.MAX_IMAGE_PIXELS

    if validation.detected_format == DocumentFormat.PDF:
        dpi = render_dpi if render_dpi is not None else settings.PDF_RENDER_DPI
        if isinstance(dpi, bool) or not isinstance(dpi, int):
            return _fail(
                PageExtractionErrorCode.INVALID_DPI,
                "render_dpi must be an integer.",
                source_format=DocumentFormat.PDF,
            )
        if dpi < _MIN_RENDER_DPI or dpi > settings.MAX_PDF_RENDER_DPI:
            return _fail(
                PageExtractionErrorCode.INVALID_DPI,
                (
                    f"render_dpi ({dpi}) must be between {_MIN_RENDER_DPI} "
                    f"and {settings.MAX_PDF_RENDER_DPI}."
                ),
                source_format=DocumentFormat.PDF,
            )
        page_limit = max_pdf_pages if max_pdf_pages is not None else settings.MAX_PDF_PAGES
        return _extract_pdf_pages(
            raw_bytes,
            dpi=dpi,
            max_pdf_pages=page_limit,
            max_width=width_limit,
            max_height=height_limit,
            max_pixels=pixel_limit,
        )

    page_limit = max_pdf_pages if max_pdf_pages is not None else settings.MAX_PDF_PAGES
    return _prepare_single_image(
        raw_bytes,
        validation.detected_format,
        max_width=width_limit,
        max_height=height_limit,
        max_pixels=pixel_limit,
        max_pages=page_limit,
    )
