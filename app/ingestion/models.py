"""Data models for document ingestion."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class DocumentStatus(str, Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    TEXT_EXTRACTED = "text_extracted"
    EXTRACTION_PENDING = "extraction_pending"
    EXTRACTED = "extracted"
    REVIEWED = "reviewed"
    EXTRACTION_FAILED = "extraction_failed"
    FAILED = "failed"


class DocumentType(str, Enum):
    FORM_16 = "form16"
    FORM_26Q = "form26q"
    RENT_RECEIPT = "rent_receipt"
    BANK_STATEMENT = "bank_statement"
    INTEREST_CERTIFICATE = "interest_certificate"
    CAPITAL_GAINS = "capital_gains"
    OTHER = "other"


class DocumentRecord(BaseModel):
    """Record of an uploaded document."""

    id: str = Field(default_factory=lambda: __import__("uuid").uuid4().hex)
    journey_id: str = ""
    file_hash: str = ""
    original_name: str = ""
    mime_type: str = ""
    file_size: int = 0
    document_type: DocumentType = DocumentType.OTHER
    status: DocumentStatus = DocumentStatus.UPLOADED
    storage_path: str = ""
    extracted_text: str = ""
    text_confidence: str = "high"  # "high" | "medium" | "low" | "ocr"
    storage_filename: str = ""
    created_at: str = Field(
        default_factory=lambda: __import__("datetime").datetime.now().isoformat()
    )

    def masked_name(self) -> str:
        """Return a safe representation for logs (no path components)."""
        return self.storage_filename or self.file_hash[:16]
