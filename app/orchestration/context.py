"""Journey context: typed accumulator that grows through the journey.

The context stores all data collected during the journey. Each field
represents data collected in a specific step. The context is persisted
to SQLite so journeys can be resumed.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.domain.models import (
    Deductions,
    IncomeHeads,
    Taxpayer,
    TaxComputation,
    RegimeComparison,
    ITRFormChoice,
    ValidationReport,
    EligibilityCheck,
    FilingSummary,
)
from app.ingestion.models import DocumentRecord
from app.extraction.extractor import ExtractedRecord
from app.orchestration.states import JourneyState


class JourneyContext(BaseModel):
    """Typed accumulator for all journey data.

    Fields are populated as the user progresses through the journey.
    All fields are Optional because they are filled incrementally.
    """

    # State 1: Welcome
    assessment_year: str = "2026-27"

    # State 2: Eligibility / Profile
    taxpayer: Taxpayer | None = None
    eligibility: EligibilityCheck | None = None
    current_state: JourneyState = JourneyState.WELCOME

    # State 3: Documents
    documents: list[DocumentRecord] = Field(default_factory=list)

    # State 4: Extraction
    extracted_records: list[ExtractedRecord] = Field(default_factory=list)

    # State 5: Review (confirmed = human-approved extracted records)
    confirmed_records: list[ExtractedRecord] = Field(default_factory=list)

    # State 6: Classification
    income: IncomeHeads | None = None
    deductions: Deductions | None = None

    # State 7: Regime
    regime_comparison: RegimeComparison | None = None
    chosen_regime: str | None = None  # "old" or "new"

    # State 8: Form
    form_choice: ITRFormChoice | None = None

    # State 9: Tax
    tax_computation: TaxComputation | None = None

    # State 10: Validation
    validation_report: ValidationReport | None = None

    # State 11: Summary
    summary: FilingSummary | None = None

    model_config = {"arbitrary_types_allowed": True}

    def has_field(self, field_name: str) -> bool:
        """Check if a field has been populated (non-None, non-empty)."""
        value = getattr(self, field_name, None)
        if value is None:
            return False
        if isinstance(value, (list, dict, str)) and len(value) == 0:
            return False
        return True

    def is_complete(self) -> bool:
        """Check if all required fields are populated."""
        required = [
            "taxpayer",
            "documents",
            "extracted_records",
            "confirmed_records",
            "income",
            "deductions",
            "regime_comparison",
            "form_choice",
            "tax_computation",
            "validation_report",
            "summary",
        ]
        return all(self.has_field(f) for f in required)
