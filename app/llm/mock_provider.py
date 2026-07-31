"""Mock LLM provider — deterministic, offline, no API keys required.

Returns pre-baked extraction results based on document type and content patterns.
Used for testing, development, and as a fallback when no LLM provider is configured.
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal, TypeVar

from pydantic import BaseModel

from app.core.errors import ExtractionError
from app.llm.base import LLMProvider
from app.llm.types import LLMResponse, LLMTokenUsage

T = TypeVar("T", bound=BaseModel)

# Character window for LLM input (truncates long documents)
MAX_LLM_INPUT_CHARS = 8000


class MockProvider(LLMProvider):
    """Deterministic mock provider that returns fixture-based responses.

    For extraction: returns a pre-baked JSON that matches the requested schema.
    For chat: returns a simple templated response.
    """

    def __init__(self, fixtures_dir: str | None = None) -> None:
        self._usage = LLMTokenUsage(prompt_tokens=0, completion_tokens=0, total_tokens=0)
        self._fixtures_dir = fixtures_dir
        self._model = "mock-gpt-0.1"

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def max_context_tokens(self) -> int:
        return 8000

    @property
    def token_usage(self) -> LLMTokenUsage:
        return self._usage

    def supports_json_mode(self) -> bool:
        return True

    async def chat(
        self,
        messages: list[Any],
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """Return a deterministic chat response for testing."""
        # Find the last user message
        user_msg = ""
        for msg in messages:
            if isinstance(msg, dict) and msg.get("role") == "user":
                user_msg = msg.get("content", "")
            elif hasattr(msg, "role") and msg.role.value == "user":
                user_msg = msg.content[:200]

        response = f"[Mock response to: {user_msg[:100]}...]"
        self._usage.prompt_tokens += len(user_msg.split())
        self._usage.completion_tokens += len(response.split())
        self._usage.total_tokens = self._usage.prompt_tokens + self._usage.completion_tokens

        return LLMResponse(content=response, usage=self._usage, model=self._model)

    def _truncate_text(self, text: str) -> str:
        """Truncate text to prevent prompt injection from very long documents."""
        if len(text) <= MAX_LLM_INPUT_CHARS:
            return text
        return text[:MAX_LLM_INPUT_CHARS] + "\n\n[DOCUMENT TRUNCATED]"

    def _get_fixture_for_schema(
        self, schema: type[BaseModel], text: str, context: str
    ) -> dict[str, Any]:
        """Return a fixture response based on document type and content patterns."""
        schema_name = schema.__name__

        # Pattern-based mock responses
        if schema_name == "Form16":
            return self._mock_form16(text)
        elif schema_name == "RentReceipt":
            return self._mock_rent_receipt(text)
        elif schema_name == "BankStatementSummary":
            return self._mock_bank_statement(text)
        elif schema_name == "InterestCertificate":
            return self._mock_interest_certificate(text)
        elif schema_name == "CapitalGainsNote":
            return self._mock_capital_gains(text)
        else:
            # Generic: try to extract any numeric fields from text
            return self._mock_generic(schema, text)

    def _mock_form16(self, text: str) -> dict[str, Any]:
        """Extract Form 16 data using regex patterns (deterministic, no LLM needed)."""
        result: dict[str, Any] = {
            "employer_name": "Not found",
            "employee_name": "Not found",
            "employee_pan": "",
            "assessment_year": "2026-27",
            "gross_salary": 0,
            "section_16_deduction": 50000,
            "net_salary": 0,
            "tax_deducted_at_source": 0,
            "tax_payable": 0,
            "tax_relief": 0,
            "extraction_confidence": 0.3,
            "extraction_sources": [],
        }

        pan_match = re.search(r"PAN[:\s]*([A-Z]{5}[0-9]{4}[A-Z])", text, re.IGNORECASE)
        if pan_match:
            result["employee_pan"] = pan_match.group(1)
            result["extraction_confidence"] = 0.8

        name_match = re.search(r"Name[:\s]*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)", text)
        if name_match:
            result["employee_name"] = name_match.group(1)
            result["extraction_confidence"] = max(result["extraction_confidence"], 0.6)

        salary_match = (
            re.search(r"Gross\s*Salary[:\s]*₹?([\d,]+\.?\d*)", text)
            if re.search(r"Gross\s*Salary", text, re.IGNORECASE)
            else None
        )
        if not salary_match:
            salary_match = re.search(r"(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)", text)
        if salary_match:
            result["gross_salary"] = int(float(salary_match.group(1).replace(",", "")))
            result["extraction_confidence"] = max(result["extraction_confidence"], 0.7)

        tds_match = (
            re.search(r"TDS[:\s]*₹?([\d,]+\.?\d*)", text, re.IGNORECASE)
            if re.search(r"TDS", text, re.IGNORECASE)
            else None
        )
        if tds_match:
            result["tax_deducted_at_source"] = int(float(tds_match.group(1).replace(",", "")))

        return result

    def _mock_rent_receipt(self, text: str) -> dict[str, Any]:
        monthly_rent = 0
        rent_match = re.search(r"₹?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)", text)
        if rent_match:
            monthly_rent = int(float(rent_match.group(1).replace(",", "")))

        return {
            "landlord_name": "Not found",
            "tenant_name": "Not found",
            "property_address": "Not found",
            "monthly_rent": monthly_rent,
            "period_from": "2026-04-01",
            "period_to": "2027-03-31",
            "extraction_confidence": 0.5 if monthly_rent else 0.1,
            "extraction_sources": [],
        }

    def _mock_bank_statement(self, text: str) -> dict[str, Any]:
        interest = 0
        interest_match = re.search(
            r"(?:interest|dividend)[:\s]*₹?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)", text, re.IGNORECASE
        )
        if interest_match:
            interest = int(float(interest_match.group(1).replace(",", "")))

        return {
            "account_number_masked": "XXXXXX1234",
            "interest_earned": interest,
            "dividend_income": 0,
            "extraction_confidence": 0.6 if interest else 0.2,
            "extraction_sources": [],
        }

    def _mock_interest_certificate(self, text: str) -> dict[str, Any]:
        interest = 0
        interest_match = re.search(
            r"₹?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)\s*(?:interest|earned)", text, re.IGNORECASE
        )
        if not interest_match:
            interest_match = re.search(r"(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)", text)
        if interest_match:
            interest = int(float(interest_match.group(1).replace(",", "")))

        return {
            "bank_name": "Not found",
            "account_number_masked": "XXXXXX1234",
            "interest_amount": interest,
            "extraction_confidence": 0.5 if interest else 0.2,
            "extraction_sources": [],
        }

    def _mock_capital_gains(self, text: str) -> dict[str, Any]:
        stcg = 0
        ltcg = 0

        stcg_match = re.search(
            r"STCG[:\s]*₹?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)", text, re.IGNORECASE
        )
        if stcg_match:
            stcg = int(float(stcg_match.group(1).replace(",", "")))

        ltcg_match = re.search(
            r"LTCG[:\s]*₹?\s*(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)", text, re.IGNORECASE
        )
        if ltcg_match:
            ltcg = int(float(ltcg_match.group(1).replace(",", "")))

        return {
            "short_term_gains": stcg,
            "long_term_gains": ltcg,
            "asset_type": "equity",
            "extraction_confidence": 0.7 if stcg or ltcg else 0.1,
            "extraction_sources": [],
        }

    def _mock_generic(self, schema: type[BaseModel], text: str) -> dict[str, Any]:
        """Generic mock: try to populate fields from text patterns."""
        from pydantic.fields import PydanticUndefined

        result: dict[str, Any] = {}
        for field_name, field_info in schema.model_fields.items():
            if field_info.default is not PydanticUndefined and field_info.default is not None:
                result[field_name] = field_info.default
            elif field_info.default_factory is not None:
                result[field_name] = field_info.default_factory()
            else:
                result[field_name] = self._generate_mock_value(field_name, field_info, text)

        result["extraction_confidence"] = 0.1
        return result

    def _generate_mock_value(self, field_name: str, field_info: Any, text: str) -> Any:
        """Generate a valid mock value for a field based on its type and constraints."""
        annotation = field_info.annotation

        # Check for pattern constraints (e.g., PAN pattern)
        pattern = field_info.pattern if hasattr(field_info, "pattern") else None
        if pattern:
            pattern_str = str(pattern)
            if "A-Z" in pattern_str and "0-9" in pattern_str and len(pattern_str) > 10:
                return "ABCDE1234F"  # PAN-like pattern

        # Try to extract from text based on field name
        if annotation is str or (
            annotation is not None and str in getattr(annotation, "__args__", [])
        ):
            extracted = self._extract_string_value(field_name, text)
            if extracted is not None:
                return extracted
            return ""

        if annotation is bool or (
            annotation is not None and bool in getattr(annotation, "__args__", [])
        ):
            return False

        if annotation is int or (
            annotation is not None and int in getattr(annotation, "__args__", [])
        ):
            extracted = self._extract_number(field_name, text)
            if extracted is not None:
                return extracted
            # Check for ge constraint
            if field_info.ge is not None:
                return max(0, field_info.ge)
            return 0

        if annotation is float or (
            annotation is not None and float in getattr(annotation, "__args__", [])
        ):
            return 0.0

        # Handle Literal types
        if hasattr(annotation, "__origin__") and annotation.__origin__ is not None:
            if hasattr(annotation, "__args__") and annotation.__args__:
                return annotation.__args__[0]  # Return first literal option

        return None

    def _extract_string_value(self, field_name: str, text: str) -> str | None:
        """Try to extract a string value from text using field name as hint."""
        # Common field name patterns
        name_patterns = {
            "name": r"Name[:\s]*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)",
            "pan": r"PAN[:\s]*([A-Z]{5}[0-9]{4}[A-Z])",
            "address": r"Address[:\s]*([^\n]+)",
            "employer_name": r"Employer[:\s]*([^\n]+)",
            "bank_name": r"Bank[:\s]*([^\n]+)",
        }

        pattern_key = None
        for key in name_patterns:
            if key in field_name.lower():
                pattern_key = key
                break

        if pattern_key and pattern_key in name_patterns:
            match = re.search(name_patterns[pattern_key], text, re.IGNORECASE)
            if match:
                return match.group(1).strip()

        return None

    def _extract_number(self, field_name: str, text: str) -> int | None:
        """Try to extract a number from text using field name as hint."""
        number_patterns = {
            "salary": r"(?:salary|gross)[:\s]*₹?\s*([\d,]+(?:\.\d{2})?)",
            "interest": r"(?:interest|rate)[:\s]*₹?\s*([\d,]+(?:\.\d{2})?)",
            "amount": r"(?:amount|total)[:\s]*₹?\s*([\d,]+(?:\.\d{2})?)",
            "rent": r"(?:rent|monthly)[:\s]*₹?\s*([\d,]+(?:\.\d{2})?)",
            "gross": r"gross[:\s]*₹?\s*([\d,]+(?:\.\d{2})?)",
        }

        pattern_key = None
        for key in number_patterns:
            if key in field_name.lower():
                pattern_key = key
                break

        if pattern_key and pattern_key in number_patterns:
            match = re.search(number_patterns[pattern_key], text, re.IGNORECASE)
            if match:
                return int(float(match.group(1).replace(",", "")))

        # Generic number extraction — handle both comma-separated and plain numbers
        match = re.search(r"₹?\s*([\d,]+(?:\.\d{2})?)", text)
        if match:
            return int(float(match.group(1).replace(",", "")))

        return None

    async def extract(
        self, schema: type[T], text: str, context: str = "", max_retries: int = 3
    ) -> T:
        """Extract structured data from text using mock/regex patterns.

        The mock provider uses regex-based extraction for known document types
        and returns default values for generic schemas.
        """
        truncated_text = self._truncate_text(text)

        for attempt in range(max_retries):
            try:
                fixture = self._get_fixture_for_schema(schema, truncated_text, context)
                instance = schema.model_validate(fixture)
                token_estimate = len(truncated_text.split()) // 4
                self._usage.prompt_tokens += token_estimate
                self._usage.completion_tokens += token_estimate // 4
                self._usage.total_tokens = self._usage.prompt_tokens + self._usage.completion_tokens
                return instance
            except Exception as exc:
                if attempt >= max_retries - 1:
                    raise ExtractionError(
                        f"Mock extraction failed after {max_retries} attempts: {exc}",
                        attempts=max_retries,
                    )
                    continue

        raise ExtractionError("Mock extraction exhausted all retries", attempts=max_retries)
