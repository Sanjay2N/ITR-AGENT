"""PDF text extraction using pypdf and OCR fallback.

For scanned PDFs (no text layer), falls back to OCR if pytesseract is available.
"""

from __future__ import annotations

from pathlib import Path

from app.core.errors import IngestionError
from app.ingestion.models import DocumentRecord


def extract_text_from_pdf(
    file_path: str | Path,
    ocr_fallback: bool = True,
) -> tuple[str, str]:
    """Extract text from a PDF file.

    Parameters
    ----------
    file_path : str | Path
        Path to the PDF file.
    ocr_fallback : bool
        Whether to try OCR if no text layer is found.

    Returns
    -------
    tuple[str, str]
        (extracted_text, confidence_level) where confidence_level is "high", "medium", "low", or "ocr".
    """
    from pypdf import PdfReader

    path = Path(file_path)
    if not path.is_file():
        raise IngestionError(f"PDF file not found: {path}")

    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        raise IngestionError(f"Failed to read PDF: {exc}")

    text_parts: list[str] = []
    total_chars = 0

    for page_num, page in enumerate(reader.pages):
        page_text = ""

        # Try text extraction first
        try:
            page_text = page.extract_text() or ""
            if page_text.strip():
                text_parts.append(page_text)
                total_chars += len(page_text)
                continue
        except Exception:
            pass

        # OCR fallback for scanned pages
        if ocr_fallback:
            ocr_text = _try_ocr_page(page, page_num)
            if ocr_text:
                text_parts.append(ocr_text)
                total_chars += len(ocr_text)

    extracted_text = "\n\n".join(text_parts)

    # Determine confidence
    if total_chars > 100:
        confidence = "high"
    elif total_chars > 0:
        confidence = "medium"
    elif ocr_fallback:
        confidence = "ocr"
    else:
        confidence = "low"

    if not extracted_text.strip():
        raise IngestionError(
            f"No text could be extracted from PDF: {path.name}. "
            "The file may be image-based and OCR is not available.",
        )

    return extracted_text, confidence


def _try_ocr_page(page: Any, page_num: int) -> str | None:
    """Attempt OCR on a single PDF page. Requires pytesseract + pillow.

    This is a placeholder — actual OCR requires pdf2image to convert
    PDF pages to images first. Returns None if OCR deps are not available.
    """
    try:
        from PIL import Image
        import pytesseract
    except ImportError:
        return None

    # In production, convert PDF page to image using pdf2image, then OCR with pytesseract
    # This requires poppler-utils and tesseract-ocr system packages
    return None


def extract_text_from_document(doc: DocumentRecord) -> tuple[str, str]:
    """Extract text from a DocumentRecord based on its type."""
    path = Path("data") / doc.storage_path

    if doc.mime_type == "application/pdf":
        return extract_text_from_pdf(path)
    elif doc.mime_type.startswith("image/"):
        return _extract_text_from_image(path)
    else:
        raise IngestionError(f"Unsupported MIME type for text extraction: {doc.mime_type}")


def _extract_text_from_image(file_path: Path) -> tuple[str, str]:
    """Extract text from an image file using OCR."""
    try:
        from PIL import Image
        import pytesseract
    except ImportError:
        raise IngestionError(
            "OCR is not available. Install with: pip install pillow pytesseract",
        )

    try:
        img = Image.open(file_path)
        text = pytesseract.image_to_string(img)
        confidence = "ocr"
        return text, confidence
    except Exception as exc:
        raise IngestionError(f"OCR failed: {exc}")


# type alias for pypdf PageObject
from typing import Any  # noqa: E402
