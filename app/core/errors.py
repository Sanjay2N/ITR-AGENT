from __future__ import annotations

from typing import Any


class ITRError(Exception):
    """Base error for all ITR agent exceptions."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationError(ITRError):
    """Raised when data fails schema or business-rule validation."""


class IngestionError(ITRError):
    """Raised when document ingestion fails (MIME, size, format)."""


class ExtractionError(ITRError):
    """Raised when LLM extraction fails or produces invalid data."""

    def __init__(self, message: str, *, doc_id: str | None = None, attempts: int = 0) -> None:
        super().__init__(message)
        self.doc_id = doc_id
        self.attempts = attempts


class ComputationError(ITRError):
    """Raised when tax computation fails (e.g., invalid regime, missing data)."""


class JourneyError(ITRError):
    """Raised when a journey state transition is invalid."""


class ConfigError(ITRError):
    """Raised when configuration is missing or invalid."""


ERROR_MESSAGES = {
    "file_too_large": "Uploaded file exceeds the maximum allowed size of {max_bytes} bytes.",
    "unsupported_file_type": "Unsupported file type: {mime_type}. Allowed: PDF, JPG, PNG.",
    "pan_format_invalid": "PAN must be 10 characters: 5 letters + 4 digits + 1 letter.",
    "invalid_journey_state": "Cannot transition from {from_state} to {to_state}.",
    "missing_required_data": "Cannot proceed: missing required field '{field}'.",
    "extraction_failed": "Failed to extract data from document after {attempts} attempts.",
    "computation_error": "Tax computation failed: {reason}.",
}
