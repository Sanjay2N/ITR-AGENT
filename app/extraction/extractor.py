"""Document type inference and extraction orchestration.

The extractor is the bridge between raw document text and typed data.
It:
1. Detects document type from text content
2. Delegates to the LLM provider for structured extraction
3. Validates the result against the Pydantic schema
4. Retries on validation failure
5. Returns an ExtractedRecord with provenance
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from app.core.errors import ExtractionError
from app.extraction.schemas import SCHEMA_REGISTRY, get_schema_for_document_type
from app.llm.base import LLMProvider
from app.llm.prompts import SCHEMA_PROMPTS


class ExtractedRecord(BaseModel):
    """A single extracted record from a document."""

    document_id: str = ""
    schema_type: str = ""
    data: dict[str, Any]
    confidence: float = 0.0
    raw_text_used: str = ""
    extraction_sources: list[str] = Field(default_factory=list)
    low_confidence_reason: str | None = None


def detect_document_type(text: str) -> str | None:
    """Detect document type from text content using pattern matching.

    Returns the document type key (e.g., 'form16', 'rent_receipt') or None.
    """
    text_lower = text.lower()

    patterns: dict[str, list[str]] = {
        "form16": [
            r"form\s*16",
            r"provisional\stax\sdeposit\s*account",
            r"employer.*pan",
            r"employee.*pan",
            r"section\s*16",
            r"tax.*deducted.*source",
        ],
        "rent_receipt": [
            r"rent\s*receipt",
            r"rent\s*agreement",
            r"landlord",
            r"monthly\s*rent",
            r"let\s*out",
        ],
        "bank_statement": [
            r"bank\s*statement",
            r"account\s*summary",
            r"interest\s*earned",
            r"dividend\s*income",
            r"transaction\s*history",
        ],
        "interest_certificate": [
            r"interest\s*certificate",
            r"fd\s*interest",
            r"fixed\s*deposit.*interest",
            r"savings\s*account.*interest",
            r"certificate.*interest",
        ],
        "capital_gains": [
            r"capital\s*gains",
            r"stcg\s*\|?\s*ltcg",
            r"short.*term.*gain",
            r"long.*term.*gain",
            r"sale.*deed",
            r"stock.*exchange",
        ],
        "form26q": [
            r"form\s*26q",
            r"tax.*deducted.*non.*salary",
        ],
    }

    for doc_type, type_patterns in patterns.items():
        for pattern in type_patterns:
            if re.search(pattern, text_lower):
                return doc_type

    return None


class ExtractionService:
    """Orchestrates LLM extraction with schema validation and retry."""

    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    async def extract_document(
        self,
        document_id: str,
        text: str,
        document_type: str | None = None,
        max_retries: int = 3,
    ) -> ExtractedRecord:
        """Extract structured data from a document's text.

        Parameters
        ----------
        document_id : str
            The storage ID of the document.
        text : str
            The raw text extracted from the document.
        document_type : str | None
            Known document type (if None, auto-detect from text).
        max_retries : int
            Maximum extraction attempts.

        Returns
        -------
        ExtractedRecord
        """
        if document_type is None:
            document_type = detect_document_type(text) or "unknown"

        schema_cls = get_schema_for_document_type(document_type)

        if schema_cls is None:
            schema_cls = type(
                document_type,
                (BaseModel,),
                {
                    "model_config": {"extra": "allow"},
                    "__annotations__": {"raw_data": str},
                    "raw_data": Field(default="", description="Raw extracted text"),
                },
            )

        context = SCHEMA_PROMPTS.get(document_type, "generic extraction")
        result = await self._llm.extract(
            schema=schema_cls,
            text=text,
            context=context,
            max_retries=max_retries,
        )

        data = result.model_dump()
        confidence = data.get("extraction_confidence", 0.0)
        sources = data.get("extraction_sources", [])

        low_confidence_reason: str | None = None
        if confidence < 0.5:
            low_confidence_reason = (
                f"Low extraction confidence ({confidence:.2f}). Review manually."
            )

        return ExtractedRecord(
            document_id=document_id,
            schema_type=schema_cls.__name__,
            data=data,
            confidence=confidence,
            raw_text_used=text[:200] if text else "",
            extraction_sources=sources,
            low_confidence_reason=low_confidence_reason,
        )
