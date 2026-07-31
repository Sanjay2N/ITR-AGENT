"""Journey orchestration: state machine controller.

The Journey class manages the FSM, enforces transitions, and coordinates
between all domain services (extraction, classification, tax engine, etc.).
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from app.classification.income import ClassificationService
from app.domain.forms import select_form
from app.domain.models import (
    Deductions,
    IncomeHeads,
    Taxpayer,
    TaxComputation,
    ITRFormChoice,
    ValidationReport,
    EligibilityCheck,
    FilingSummary,
    Reason,
)
from app.domain.regimes import compare_regimes
from app.domain.tax_engine import compute_tax
from app.domain.validation import validate
from app.extraction.extractor import ExtractionService, ExtractedRecord
from app.ingestion.models import DocumentRecord, DocumentStatus
from app.ingestion.pdf import extract_text_from_pdf, _extract_text_from_image
from app.llm.base import LLMProvider
from app.orchestration.audit import AuditTrail
from app.orchestration.context import JourneyContext
from app.orchestration.states import JourneyState, TRANSITION_GRAPH, is_valid_transition


class Journey:
    """Orchestrates the ITR filing journey as a deterministic state machine.

    The journey progresses through 12 states. Each state has specific
    entry requirements and produces specific outputs. The journey
    can be paused and resumed at any state.
    """

    def __init__(
        self,
        journey_id: str,
        context: JourneyContext | None = None,
        llm: LLMProvider | None = None,
        extraction_service: ExtractionService | None = None,
        classification_service: ClassificationService | None = None,
    ) -> None:
        self._id = journey_id
        self._context = context or JourneyContext()
        self._llm = llm
        self._extraction_service = extraction_service or (ExtractionService(llm) if llm else None)
        self._classification_service = classification_service or ClassificationService()
        self._audit = AuditTrail(journey_id)

    @property
    def id(self) -> str:
        return self._id

    @property
    def context(self) -> JourneyContext:
        return self._context

    @property
    def current_state(self) -> JourneyState:
        return self._context.current_state

    @property
    def audit(self) -> AuditTrail:
        return self._audit

    def can_transition_to(self, new_state: JourneyState) -> bool:
        """Check if a transition to the given state is allowed."""
        if not is_valid_transition(self._context.current_state, new_state):
            return False
        return True

    def _find_transition(self, from_state: JourneyState, to_state: JourneyState) -> Any:
        """Find a transition definition."""
        from app.orchestration.states import ALL_TRANSITIONS

        for t in ALL_TRANSITIONS:
            if t.from_state == from_state and t.to_state == to_state:
                return t
        return None

    async def set_profile(self, taxpayer: Taxpayer) -> None:
        """State 1-2: Set taxpayer profile and eligibility."""
        self._context.taxpayer = taxpayer
        eligibility = self._check_eligibility(taxpayer)
        self._context.eligibility = eligibility
        self._context.current_state = JourneyState.ELIGIBILITY

        self._audit.record(
            step="eligibility",
            action="profile_set",
            data={"pan_masked": taxpayer.masked_pan(), "eligible": eligibility.eligible},
            actor="user",
        )

    def _check_eligibility(self, taxpayer: Taxpayer) -> EligibilityCheck:
        """Check if the taxpayer is eligible to use the assistant."""
        allowed = ["individual", "huf"]

        check_reasons: list[Reason] = [
            Reason(
                rule_ref="eligibility-individual",
                explanation="Individual taxpayers can use this assistant.",
                severity="info",
            )
        ]

        if taxpayer.filing_status.value not in ("individual", "huf"):
            check_reasons.append(
                Reason(
                    rule_ref="eligibility-complex",
                    explanation=f"Filing status '{taxpayer.filing_status.value}' may require additional forms.",
                    severity="info",
                )
            )
        else:
            allowed.append(taxpayer.filing_status.value)

        return EligibilityCheck(
            eligible=True,
            reasons=check_reasons,
            allowed_filing_statuses=list(set(allowed)),
        )

    async def upload_document(
        self, file_data: bytes, original_name: str, content_type: str | None = None
    ) -> DocumentRecord:
        """State 3: Upload and validate a document. Returns the DocumentRecord."""
        from app.ingestion.documents import save_document

        doc = save_document(io.BytesIO(file_data), original_name, content_type, journey_id=self._id)
        self._context.documents.append(doc)

        self._audit.record(
            step="documents",
            action="document_uploaded",
            data={
                "filename": doc.original_name,
                "mime": doc.mime_type,
                "size": doc.file_size,
                "doc_type": doc.document_type.value,
            },
            actor="user",
        )
        return doc

    async def run_extraction(self, doc: DocumentRecord) -> ExtractedRecord:
        """State 4: Extract structured data from a document."""
        if self._extraction_service is None or self._llm is None:
            raise RuntimeError(
                "LLM provider is required for extraction. Use mock provider for offline mode."
            )

        doc.status = DocumentStatus.PROCESSING
        self._audit.record(
            step="extraction",
            action="extraction_started",
            data={"doc_id": doc.id, "doc_type": doc.document_type.value},
        )

        # Extract text from PDF
        if doc.mime_type == "application/pdf":
            text, confidence = extract_text_from_pdf(doc.storage_path)
            doc.extracted_text = text
            doc.text_confidence = confidence
        elif doc.mime_type.startswith("image/"):
            text, confidence = _extract_text_from_image(Path(doc.storage_path))
            doc.extracted_text = text
            doc.text_confidence = confidence
        else:
            raise ValueError(f"Cannot extract text from MIME type: {doc.mime_type}")

        # Run LLM extraction
        record = await self._extraction_service.extract_document(
            document_id=doc.id,
            text=text,
            document_type=doc.document_type.value,
        )

        doc.status = (
            DocumentStatus.EXTRACTED
            if record.confidence >= 0.3
            else DocumentStatus.EXTRACTION_FAILED
        )

        if record.low_confidence_reason:
            self._audit.record(
                step="extraction",
                action="low_confidence",
                data={
                    "doc_id": doc.id,
                    "confidence": record.confidence,
                    "reason": record.low_confidence_reason,
                },
            )

        self._context.extracted_records.append(record)
        self._audit.record(
            step="extraction",
            action="extraction_completed",
            data={
                "doc_id": doc.id,
                "schema": record.schema_type,
                "confidence": record.confidence,
            },
        )
        return record

    async def advance_to_extraction(self) -> None:
        """Transition to the extraction step."""
        self._context.current_state = JourneyState.EXTRACTION
        self._audit.record(
            step="extraction",
            action="state_entered",
            data={"documents_count": len(self._context.documents)},
        )

    def confirm_record(self, record_id: str, corrections: dict[str, Any] | None = None) -> None:
        """State 5: Mark a record as confirmed (human review). Apply corrections."""
        self._context.current_state = JourneyState.REVIEW

        for record in self._context.extracted_records:
            if record.document_id == record_id:
                if corrections:
                    for key, value in corrections.items():
                        if key in record.data:
                            record.data[key] = value
                            record.confidence = min(record.confidence + 0.3, 1.0)
                if record not in self._context.confirmed_records:
                    self._context.confirmed_records.append(record)
                self._audit.record(
                    step="review",
                    action="record_confirmed",
                    data={"doc_id": record_id, "corrected": bool(corrections)},
                    actor="user",
                )
                return

        raise ValueError(f"Record not found: {record_id}")

    async def classify(self) -> None:
        """State 6: Classify extracted records into income heads and deductions."""
        records = self._context.confirmed_records or self._context.extracted_records
        income, deductions = self._classification_service.classify_all(records)

        self._context.income = income
        self._context.deductions = deductions
        self._context.current_state = JourneyState.CLASSIFICATION

        self._audit.record(
            step="classification",
            action="classification_completed",
            data={
                "gti_old": income.gross_total_income("old"),
                "total_deductions": deductions.total,
            },
        )

    async def compare_regimes(self) -> None:
        """State 7: Compare old vs new tax regime."""
        if self._context.income is None or self._context.deductions is None:
            raise RuntimeError("Must complete classification before regime comparison.")
        if self._context.taxpayer is None:
            raise RuntimeError("Must set taxpayer profile first.")

        comparison = compare_regimes(
            self._context.income,
            self._context.deductions,
            self._context.taxpayer,
            assessment_year=self._context.assessment_year,
        )
        self._context.regime_comparison = comparison
        self._context.chosen_regime = comparison.recommended
        self._context.current_state = JourneyState.REGIME

        self._audit.record(
            step="regime",
            action="regime_compared",
            data={
                "recommended": comparison.recommended,
                "old_net_tax": comparison.old.net_tax,
                "new_net_tax": comparison.new.net_tax,
            },
        )

    def choose_regime(self, regime: str) -> None:
        """Set the taxpayer's chosen regime (may differ from recommendation)."""
        if regime not in ("old", "new"):
            raise ValueError(f"Invalid regime: {regime}")
        self._context.chosen_regime = regime
        self._audit.record(
            step="regime",
            action="regime_selected",
            data={
                "chosen": regime,
                "recommended": self._context.regime_comparison.recommended
                if self._context.regime_comparison
                else None,
            },
            actor="user",
        )

    def select_form(self) -> ITRFormChoice:
        """State 8: Select the appropriate ITR form."""
        if self._context.taxpayer is None:
            raise RuntimeError("Must set taxpayer profile first.")
        if self._context.income is None:
            raise RuntimeError("Must complete classification first.")

        choice = select_form(
            self._context.taxpayer,
            self._context.income,
            self._context.deductions or Deductions(),
        )
        self._context.form_choice = choice
        self._context.current_state = JourneyState.FORM

        self._audit.record(
            step="form",
            action="form_selected",
            data={"form": choice.form.value, "rule": choice.reason.rule_ref},
        )
        return choice

    async def compute_taxes(self, regime: str | None = None) -> TaxComputation:
        """State 9: Compute tax for the chosen regime.

        If regime is None, uses the taxpayer's chosen regime from the comparison.
        """
        if regime is None:
            regime = self._context.chosen_regime or "old"

        if self._context.income is None:
            raise RuntimeError("Must complete classification first.")
        if self._context.taxpayer is None:
            raise RuntimeError("Must set taxpayer profile first.")

        computation = compute_tax(
            self._context.income,
            self._context.deductions or Deductions(),
            self._context.taxpayer,
            regime=regime,  # type: ignore[arg-type]
            assessment_year=self._context.assessment_year,
        )
        self._context.tax_computation = computation
        self._context.current_state = JourneyState.TAX

        self._audit.record(
            step="tax",
            action="tax_computed",
            data={
                "regime": regime,
                "gti": computation.gross_total_income,
                "taxable": computation.taxable_income,
                "net_tax": computation.net_tax,
            },
        )
        return computation

    def validate_all(self) -> ValidationReport:
        """State 10: Validate completeness and consistency."""
        report = validate(
            self._context.taxpayer,
            self._context.income,
            self._context.deductions,
        )
        self._context.validation_report = report
        self._context.current_state = JourneyState.VALIDATION

        self._audit.record(
            step="validation",
            action="validation_completed",
            data={
                "passed": report.passed,
                "errors": len(report.errors),
                "warnings": len(report.warnings),
                "missing_docs": len(report.missing_documents),
            },
        )
        return report

    async def generate_summary(self) -> FilingSummary:
        """State 11: Generate the filing-ready summary."""
        from app.reporting.summaries import generate_summary

        summary = generate_summary(self._context)
        self._context.summary = summary
        self._context.current_state = JourneyState.SUMMARY

        self._audit.record(
            step="summary",
            action="summary_generated",
        )
        return summary

    async def complete(self) -> None:
        """State 12: Mark journey as complete."""
        self._context.current_state = JourneyState.COMPLETE
        self._audit.record(
            step="complete",
            action="journey_completed",
            data={"states_visited": len(self._audit.events)},
        )

    def resume(self, from_state: JourneyState) -> bool:
        """Resume a journey from a specific state."""
        if from_state != self._context.current_state:
            self._context.current_state = from_state
            self._audit.record(step=str(from_state), action="journey_resumed")
            return True
        return False

    def allowed_next_states(self) -> list[str]:
        """Return the list of states the user can navigate to next."""
        return [s.value for s in TRANSITION_GRAPH.get(self._context.current_state, [])]
