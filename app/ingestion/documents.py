"""Secure document ingestion: validation, MIME checking, storage.

Security measures:
- MIME type sniffing (not just extension)
- Extension allow-list
- File size limits
- SHA-256 content hashing for filenames (prevents path traversal)
- Files stored outside web root
"""

from __future__ import annotations

import hashlib
import imghdr
from pathlib import Path
from typing import BinaryIO

from app.core.config import Settings, get_settings
from app.core.errors import IngestionError
from app.ingestion.models import DocumentRecord, DocumentStatus, DocumentType

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".tiff", ".tif"}
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/tiff",
}


def _detect_mime_type(file_path: Path) -> str:
    """Detect MIME type using imghdr and file magic bytes."""
    # Try imghdr first (for images)
    img_type = imghdr.what(str(file_path))
    if img_type:
        mime_map = {
            "jpeg": "image/jpeg",
            "jpg": "image/jpeg",
            "png": "image/png",
            "gif": "image/gif",
            "tiff": "image/tiff",
            "bmp": "image/bmp",
        }
        return mime_map.get(img_type, f"image/{img_type}")

    # Check for PDF magic bytes
    with open(file_path, "rb") as f:
        header = f.read(5)
    if header.startswith(b"%PDF-"):
        return "application/pdf"

    # Fallback
    return "application/octet-stream"


def _get_extension_for_mime(mime: str) -> str | None:
    """Return the expected file extension for a MIME type."""
    mime_ext = {
        "application/pdf": ".pdf",
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/tiff": ".tiff",
    }
    return mime_ext.get(mime)


def validate_file(
    file_data: bytes, filename: str, content_type: str | None = None
) -> tuple[str, str]:
    """Validate an uploaded file's content and type.

    Returns (file_hash, detected_mime_type) if valid.
    Raises IngestionError if the file fails validation.
    """
    settings: Settings = get_settings()

    # Check file size
    if len(file_data) > settings.max_upload_bytes:
        raise IngestionError(
            f"File too large: {len(file_data)} bytes (max: {settings.max_upload_bytes} bytes)",
        )

    if len(file_data) == 0:
        raise IngestionError("File is empty.")

    # Detect MIME type from magic bytes
    # Create a temporary file to use imghdr
    import tempfile

    with tempfile.NamedTemporaryFile(suffix="_magic", delete=False) as tmp:
        tmp.write(file_data)
        tmp_path = Path(tmp.name)

    try:
        detected_mime = _detect_mime_type(tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    # If content_type was provided, use it only as a hint; prefer detected MIME
    effective_mime = detected_mime

    # Check allow-list — must be PDF or image
    if effective_mime not in ALLOWED_MIME_TYPES:
        raise IngestionError(
            f"Unsupported file type: {effective_mime}. "
            f"Allowed: PDF (.pdf) or images (.jpg, .png, .tiff).",
        )

    # Verify extension consistency
    ext = Path(filename).suffix.lower()
    expected_ext = _get_extension_for_mime(effective_mime)
    if ext and expected_ext and ext != expected_ext:
        # Allow JPEG to have .jpeg or .jpg extension
        if not (ext in (".jpg", ".jpeg") and expected_ext == ".jpg"):
            raise IngestionError(
                f"File extension '{ext}' does not match detected type '{effective_mime}'.",
            )

    # Compute content hash
    file_hash = hashlib.sha256(file_data).hexdigest()

    return file_hash, effective_mime


def store_document(file_data: bytes, file_hash: str, settings: Settings | None = None) -> str:
    """Store document on disk using a content-hash-based path.

    Returns the storage path relative to the document storage root.
    """
    if settings is None:
        settings = get_settings()

    storage_root = Path(settings.document_storage_path)
    storage_root.mkdir(parents=True, exist_ok=True)

    # Use hash[:2] as subdirectory for filesystem distribution
    subdir = storage_root / file_hash[:2]
    subdir.mkdir(parents=True, exist_ok=True)

    # Store with hash-based filename, no original name used
    ext = ".pdf"  # Will be overridden by caller
    storage_path = subdir / file_hash

    with open(storage_path, "wb") as f:
        f.write(file_data)

    return str(storage_path.relative_to(storage_root.parent))


def save_document(
    file_data: BinaryIO,
    original_name: str,
    content_type: str | None,
    journey_id: str = "",
    settings: Settings | None = None,
) -> DocumentRecord:
    """Full pipeline: read, validate, store, return DocumentRecord.

    Steps:
    1. Read file data
    2. Validate (size, MIME type, extension)
    3. Store with hash-based filename
    4. Return DocumentRecord
    """
    if settings is None:
        settings = get_settings()

    data = file_data.read() if hasattr(file_data, "read") else file_data
    file_hash, mime_type = validate_file(data, original_name, content_type)

    # Determine document type from filename/content
    document_type = _infer_document_type(original_name, data[:500])

    # Store the file
    storage_path = store_document(data, file_hash, settings)

    # Sanitize original filename for storage (never use in path)
    safe_name = Path(original_name).name  # strips any path components

    return DocumentRecord(
        journey_id=journey_id,
        file_hash=file_hash,
        original_name=safe_name,
        mime_type=mime_type,
        file_size=len(data),
        document_type=document_type,
        status=DocumentStatus.UPLOADED,
        storage_path=storage_path,
        storage_filename=file_hash,
    )


def _infer_document_type(filename: str, header_bytes: bytes) -> DocumentType:
    """Infer document type from filename (best-effort, pre-extraction)."""
    name_lower = filename.lower()

    if "form16" in name_lower or "form_16" in name_lower or "form-16" in name_lower:
        return DocumentType.FORM_16
    elif "form26q" in name_lower or "form_26q" in name_lower:
        return DocumentType.FORM_26Q
    elif "rent" in name_lower and ("receipt" in name_lower or "agreement" in name_lower):
        return DocumentType.RENT_RECEIPT
    elif "bank" in name_lower or "statement" in name_lower:
        return DocumentType.BANK_STATEMENT
    elif "interest" in name_lower and "certificate" in name_lower:
        return DocumentType.INTEREST_CERTIFICATE
    elif "capital" in name_lower and "gain" in name_lower:
        return DocumentType.CAPITAL_GAINS
    else:
        return DocumentType.OTHER
