"""Secure in-memory PDF and image upload validation using PyMuPDF and Pillow.

Security guarantees:
- Validates magic-byte file signatures; never trusts filename or MIME type alone.
- Rejects extension/content and MIME/content mismatches.
- Enforces centralized size, page-count, dimension, and pixel-count limits.
- Preserves Pillow's decompression bomb protections (never disables MAX_IMAGE_PIXELS).
- Performs all validation strictly in memory (no permanent disk writes, no content logging).
- Never exposes raw library exceptions, tracebacks, or filesystem paths.
"""

import io
from pathlib import Path

import pymupdf
from PIL import Image, ImageFile

from app.core.config import settings
from app.document_processing.models import (
    DocumentFormat,
    DocumentValidationErrorCode,
    DocumentValidationResult,
)

# Ensure truncated images are rejected rather than silently loaded
ImageFile.LOAD_TRUNCATED_IMAGES = False

_PDF_SIGNATURE = b"%PDF-"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SIGNATURE = b"\xff\xd8\xff"
_BMP_SIGNATURE = b"BM"
_TIFF_LE_SIGNATURE = b"II*\x00"
_TIFF_BE_SIGNATURE = b"MM\x00*"
_GIF87_SIGNATURE = b"GIF87a"
_GIF89_SIGNATURE = b"GIF89a"
_HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"}

_FORMAT_TO_MIME: dict[DocumentFormat, str] = {
    DocumentFormat.PDF: "application/pdf",
    DocumentFormat.PNG: "image/png",
    DocumentFormat.JPEG: "image/jpeg",
    DocumentFormat.WEBP: "image/webp",
    DocumentFormat.BMP: "image/bmp",
    DocumentFormat.TIFF: "image/tiff",
    DocumentFormat.GIF: "image/gif",
    DocumentFormat.HEIC: "image/heic",
}

_EXTENSION_TO_FORMAT: dict[str, DocumentFormat] = {
    ".pdf": DocumentFormat.PDF,
    ".png": DocumentFormat.PNG,
    ".jpg": DocumentFormat.JPEG,
    ".jpeg": DocumentFormat.JPEG,
    ".webp": DocumentFormat.WEBP,
    ".bmp": DocumentFormat.BMP,
    ".tif": DocumentFormat.TIFF,
    ".tiff": DocumentFormat.TIFF,
    ".gif": DocumentFormat.GIF,
    ".heic": DocumentFormat.HEIC,
    ".heif": DocumentFormat.HEIC,
}

_MIME_TO_FORMAT: dict[str, DocumentFormat] = {
    "application/pdf": DocumentFormat.PDF,
    "image/png": DocumentFormat.PNG,
    "image/jpeg": DocumentFormat.JPEG,
    "image/jpg": DocumentFormat.JPEG,
    "image/webp": DocumentFormat.WEBP,
    "image/bmp": DocumentFormat.BMP,
    "image/x-ms-bmp": DocumentFormat.BMP,
    "image/tiff": DocumentFormat.TIFF,
    "image/tif": DocumentFormat.TIFF,
    "image/gif": DocumentFormat.GIF,
    "image/heic": DocumentFormat.HEIC,
    "image/heif": DocumentFormat.HEIC,
}

_PILLOW_FORMAT_TO_DOCUMENT_FORMAT: dict[str, DocumentFormat] = {
    "PNG": DocumentFormat.PNG,
    "JPEG": DocumentFormat.JPEG,
    "WEBP": DocumentFormat.WEBP,
    "BMP": DocumentFormat.BMP,
    "TIFF": DocumentFormat.TIFF,
    "GIF": DocumentFormat.GIF,
    "HEIF": DocumentFormat.HEIC,
    "HEIC": DocumentFormat.HEIC,
}


def _register_optional_heif() -> bool:
    """Register pillow-heif opener if available without requiring it as a hard dependency."""
    try:
        import pillow_heif  # type: ignore[import-not-found]

        pillow_heif.register_heif_opener()
        return True
    except Exception:
        return False


_HEIF_AVAILABLE = _register_optional_heif()


def _reject(
    file_size_bytes: int,
    error_code: DocumentValidationErrorCode,
    message: str,
) -> DocumentValidationResult:
    return DocumentValidationResult(
        is_valid=False,
        file_size_bytes=file_size_bytes,
        error_code=error_code,
        message=message,
    )


def _detect_signature(content: bytes) -> DocumentFormat | None:
    if content.startswith(_PDF_SIGNATURE):
        return DocumentFormat.PDF
    if content.startswith(_PNG_SIGNATURE):
        return DocumentFormat.PNG
    if content.startswith(_JPEG_SIGNATURE):
        return DocumentFormat.JPEG
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return DocumentFormat.WEBP
    if content.startswith(_BMP_SIGNATURE):
        return DocumentFormat.BMP
    if content.startswith(_TIFF_LE_SIGNATURE) or content.startswith(_TIFF_BE_SIGNATURE):
        return DocumentFormat.TIFF
    if content.startswith(_GIF87_SIGNATURE) or content.startswith(_GIF89_SIGNATURE):
        return DocumentFormat.GIF
    if len(content) >= 12 and content[4:8] == b"ftyp" and content[8:12] in _HEIC_BRANDS:
        return DocumentFormat.HEIC
    return None


def _validate_pdf_bytes(
    content: bytes,
    max_pdf_pages: int,
) -> DocumentValidationResult:
    size = len(content)
    doc: pymupdf.Document | None = None
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception:
        return _reject(
            size,
            DocumentValidationErrorCode.CORRUPT_PDF,
            "Uploaded PDF is malformed or cannot be opened.",
        )

    try:
        if doc.is_encrypted or doc.needs_pass:
            return _reject(
                size,
                DocumentValidationErrorCode.ENCRYPTED_PDF,
                "Encrypted or password-protected PDF files are not supported.",
            )

        page_count = doc.page_count
        if page_count <= 0:
            return _reject(
                size,
                DocumentValidationErrorCode.EMPTY_PDF,
                "Uploaded PDF contains no pages.",
            )

        if page_count > max_pdf_pages:
            return _reject(
                size,
                DocumentValidationErrorCode.TOO_MANY_PAGES,
                f"Uploaded PDF has {page_count} pages, exceeding the limit of {max_pdf_pages} pages.",
            )

        # Safely verify page tree and basic metadata without rendering pages
        _ = doc.metadata
        first_page = doc[0]
        rect = first_page.rect
        if rect is None or rect.width <= 0 or rect.height <= 0:
            return _reject(
                size,
                DocumentValidationErrorCode.CORRUPT_PDF,
                "Uploaded PDF page metadata is invalid or unreadable.",
            )

        return DocumentValidationResult(
            is_valid=True,
            detected_format=DocumentFormat.PDF,
            detected_mime_type=_FORMAT_TO_MIME[DocumentFormat.PDF],
            file_size_bytes=size,
            page_count=page_count,
            message=f"Valid PDF document ({page_count} page(s)).",
        )
    except Exception:
        return _reject(
            size,
            DocumentValidationErrorCode.CORRUPT_PDF,
            "Uploaded PDF structure or metadata is corrupt.",
        )
    finally:
        if doc is not None:
            doc.close()


def _validate_image_bytes(
    content: bytes,
    expected_format: DocumentFormat,
    max_width: int,
    max_height: int,
    max_pixels: int,
) -> DocumentValidationResult:
    size = len(content)

    if expected_format == DocumentFormat.HEIC and not _HEIF_AVAILABLE:
        return _reject(
            size,
            DocumentValidationErrorCode.UNSUPPORTED_FORMAT,
            "HEIC/HEIF conversion is not enabled on this server. Please upload JPG, PNG, WEBP, or PDF.",
        )

    # Pass 1: inspect header, format, dimensions, and verify structural integrity
    try:
        with Image.open(io.BytesIO(content)) as img:
            pil_format = (img.format or "").upper()
            actual_format = _PILLOW_FORMAT_TO_DOCUMENT_FORMAT.get(pil_format)
            if actual_format != expected_format:
                return _reject(
                    size,
                    DocumentValidationErrorCode.CORRUPT_IMAGE,
                    "Image content does not match a valid supported image structure.",
                )

            width, height = img.size
            if width <= 0 or height <= 0:
                return _reject(
                    size,
                    DocumentValidationErrorCode.CORRUPT_IMAGE,
                    "Image dimensions are invalid.",
                )

            if width > max_width or height > max_height or (width * height) > max_pixels:
                return _reject(
                    size,
                    DocumentValidationErrorCode.IMAGE_DIMENSIONS_EXCEEDED,
                    (
                        f"Image dimensions ({width}x{height}) exceed allowed limits "
                        f"({max_width}x{max_height}, max {max_pixels} pixels)."
                    ),
                )

            img.verify()
    except Image.DecompressionBombError:
        return _reject(
            size,
            DocumentValidationErrorCode.IMAGE_DIMENSIONS_EXCEEDED,
            "Image exceeds safe pixel decompression limits.",
        )
    except Exception:
        return _reject(
            size,
            DocumentValidationErrorCode.CORRUPT_IMAGE,
            "Uploaded image is corrupt, truncated, or unreadable.",
        )

    # Pass 2: decode image data after dimension bounds pass to catch truncated pixel streams
    try:
        with Image.open(io.BytesIO(content)) as img_check:
            img_check.load()
    except Image.DecompressionBombError:
        return _reject(
            size,
            DocumentValidationErrorCode.IMAGE_DIMENSIONS_EXCEEDED,
            "Image exceeds safe pixel decompression limits.",
        )
    except Exception:
        return _reject(
            size,
            DocumentValidationErrorCode.CORRUPT_IMAGE,
            "Uploaded image data is corrupt or truncated.",
        )

    return DocumentValidationResult(
        is_valid=True,
        detected_format=expected_format,
        detected_mime_type=_FORMAT_TO_MIME[expected_format],
        file_size_bytes=size,
        image_width=width,
        image_height=height,
        message=f"Valid {expected_format.value.upper()} image ({width}x{height}).",
    )


def validate_document(
    content: bytes,
    *,
    filename: str | None = None,
    content_type: str | None = None,
    max_file_size_bytes: int | None = None,
    max_pdf_pages: int | None = None,
    max_image_width: int | None = None,
    max_image_height: int | None = None,
    max_image_pixels: int | None = None,
) -> DocumentValidationResult:
    """Validate an uploaded PDF, PNG, or JPEG file strictly in memory."""
    if not isinstance(content, (bytes, bytearray)):
        return _reject(
            0,
            DocumentValidationErrorCode.INVALID_INPUT,
            "Document content must be raw bytes.",
        )

    raw_bytes = bytes(content)
    size = len(raw_bytes)

    if size == 0:
        return _reject(
            0,
            DocumentValidationErrorCode.EMPTY_FILE,
            "Uploaded file is empty.",
        )

    size_limit = (
        max_file_size_bytes
        if max_file_size_bytes is not None
        else settings.MAX_UPLOAD_FILE_SIZE_BYTES
    )
    if size > size_limit:
        return _reject(
            size,
            DocumentValidationErrorCode.FILE_TOO_LARGE,
            f"Uploaded file size ({size} bytes) exceeds maximum limit of {size_limit} bytes.",
        )

    # Validate file signature (magic bytes) first
    detected_format = _detect_signature(raw_bytes)
    if detected_format is None:
        return _reject(
            size,
            DocumentValidationErrorCode.UNSUPPORTED_FORMAT,
            "Unsupported file format. Accepted formats: PDF, PNG, JPG, JPEG, WEBP, BMP, TIFF, GIF.",
        )

    # Validate filename extension if supplied
    if filename is not None:
        if not isinstance(filename, str) or not filename.strip():
            return _reject(
                size,
                DocumentValidationErrorCode.INVALID_INPUT,
                "Provided filename is invalid.",
            )
        suffix = Path(filename.strip()).suffix.lower()
        if suffix not in _EXTENSION_TO_FORMAT:
            return _reject(
                size,
                DocumentValidationErrorCode.UNSUPPORTED_FORMAT,
                "Unsupported file extension. Allowed: .pdf, .png, .jpg, .jpeg, .webp, .bmp, .tif, .tiff, .gif, .heic, .heif.",
            )
        if _EXTENSION_TO_FORMAT[suffix] != detected_format:
            return _reject(
                size,
                DocumentValidationErrorCode.EXTENSION_MISMATCH,
                "File extension does not match the actual file content.",
            )

    # Validate client-provided MIME type if supplied
    if content_type is not None:
        if not isinstance(content_type, str) or not content_type.strip():
            return _reject(
                size,
                DocumentValidationErrorCode.INVALID_INPUT,
                "Provided content type is invalid.",
            )
        normalized_mime = content_type.split(";", maxsplit=1)[0].strip().lower()
        if normalized_mime not in _MIME_TO_FORMAT:
            return _reject(
                size,
                DocumentValidationErrorCode.UNSUPPORTED_FORMAT,
                "Unsupported MIME type. Allowed: PDF and standard image formats (PNG, JPEG, WEBP, BMP, TIFF, GIF).",
            )
        if _MIME_TO_FORMAT[normalized_mime] != detected_format:
            return _reject(
                size,
                DocumentValidationErrorCode.MIME_MISMATCH,
                "Declared MIME type does not match the actual file content.",
            )

    if detected_format == DocumentFormat.PDF:
        page_limit = max_pdf_pages if max_pdf_pages is not None else settings.MAX_PDF_PAGES
        return _validate_pdf_bytes(raw_bytes, page_limit)

    width_limit = max_image_width if max_image_width is not None else settings.MAX_IMAGE_WIDTH
    height_limit = max_image_height if max_image_height is not None else settings.MAX_IMAGE_HEIGHT
    pixel_limit = max_image_pixels if max_image_pixels is not None else settings.MAX_IMAGE_PIXELS
    return _validate_image_bytes(
        raw_bytes,
        detected_format,
        width_limit,
        height_limit,
        pixel_limit,
    )
