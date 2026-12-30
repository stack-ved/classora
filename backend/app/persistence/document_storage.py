"""Local filesystem storage adapter for original uploaded PDF and image documents.

Security guarantees:
- Generates opaque server-controlled storage keys (`<uuid4_hex>.<ext>`); never uses
  client-supplied filenames as filesystem paths.
- Strictly validates storage keys against a flat regex and resolves paths inside the
  configured storage root to prevent path traversal.
- Preserves original uploaded bytes bit-for-bit using atomic file replacement.
- Never exposes filesystem paths in error messages or return values.
"""

import os
from pathlib import Path
import re
from uuid import uuid4

from app.core.config import BACKEND_ROOT, Settings
from app.document_processing.models import DocumentFormat
from app.persistence.database import PersistenceError, RecordNotFoundError

_STORAGE_KEY_PATTERN = re.compile(r"^[0-9a-f]{32}\.(pdf|png|jpg|webp|bmp|tiff|gif|heic)$")

_FORMAT_EXTENSIONS: dict[DocumentFormat, str] = {
    DocumentFormat.PDF: "pdf",
    DocumentFormat.PNG: "png",
    DocumentFormat.JPEG: "jpg",
    DocumentFormat.WEBP: "webp",
    DocumentFormat.BMP: "bmp",
    DocumentFormat.TIFF: "tiff",
    DocumentFormat.GIF: "gif",
    DocumentFormat.HEIC: "heic",
}


class DocumentStorageError(PersistenceError):
    """Safe storage error for local document persistence failures."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(code, message)


class InvalidStorageKeyError(DocumentStorageError):
    """Raised when a storage reference fails strict key or containment validation."""

    def __init__(self, message: str = "Invalid document storage reference.") -> None:
        super().__init__("invalid_storage_key", message)


class DocumentNotFoundError(RecordNotFoundError):
    """Raised when a referenced document file does not exist in storage."""

    def __init__(self, message: str = "Original document is not available in storage.") -> None:
        super().__init__(message)


class LocalDocumentStorage:
    """Minimal, path-traversal-safe local filesystem adapter for original documents."""

    def __init__(self, root_dir: str | Path) -> None:
        raw = str(root_dir).strip()
        if not raw:
            raise ValueError("root_dir must be a non-empty path.")
        path = Path(raw)
        if not path.is_absolute():
            path = BACKEND_ROOT / path
        self._root_dir = path.resolve()

    @classmethod
    def from_settings(cls, app_settings: Settings) -> "LocalDocumentStorage":
        """Construct LocalDocumentStorage from centralized application settings."""
        return cls(app_settings.DOCUMENT_STORAGE_PATH)

    def _resolve_safe_path(self, storage_key: str) -> Path:
        if not isinstance(storage_key, str) or not _STORAGE_KEY_PATTERN.fullmatch(storage_key):
            raise InvalidStorageKeyError()
        candidate = (self._root_dir / storage_key).resolve()
        try:
            candidate.relative_to(self._root_dir)
        except ValueError as exc:
            raise InvalidStorageKeyError() from exc
        return candidate

    def store(self, content: bytes, source_format: DocumentFormat) -> str:
        """Persist validated document bytes unmodified and return an opaque storage key."""
        if not isinstance(content, (bytes, bytearray)) or len(content) == 0:
            raise DocumentStorageError(
                "empty_document",
                "Cannot store empty document content.",
            )
        ext = _FORMAT_EXTENSIONS.get(source_format)
        if ext is None:
            raise DocumentStorageError(
                "unsupported_document_format",
                "Unsupported document format for storage.",
            )

        storage_key = f"{uuid4().hex}.{ext}"
        target_path = self._resolve_safe_path(storage_key)
        tmp_path = self._root_dir / f".{storage_key}.tmp"

        try:
            self._root_dir.mkdir(parents=True, exist_ok=True)
            with open(tmp_path, "wb") as fh:
                fh.write(content)
            os.replace(tmp_path, target_path)
        except OSError as exc:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
            raise DocumentStorageError(
                "document_write_failed",
                "Failed to persist original document.",
            ) from exc

        return storage_key

    def retrieve(self, storage_key: str) -> bytes:
        """Read and return the exact original bytes for a validated storage key."""
        target_path = self._resolve_safe_path(storage_key)
        if not target_path.is_file():
            raise DocumentNotFoundError()
        try:
            return target_path.read_bytes()
        except OSError as exc:
            raise DocumentStorageError(
                "document_read_failed",
                "Failed to read stored document.",
            ) from exc

    def exists(self, storage_key: str | None) -> bool:
        """Return True iff `storage_key` is valid and its file exists on disk."""
        if not storage_key:
            return False
        try:
            target_path = self._resolve_safe_path(storage_key)
        except InvalidStorageKeyError:
            return False
        return target_path.is_file()

    def delete(self, storage_key: str) -> None:
        """Delete a stored file (used for orphan cleanup when DB persistence fails)."""
        target_path = self._resolve_safe_path(storage_key)
        try:
            if target_path.is_file():
                target_path.unlink()
        except OSError:
            pass
