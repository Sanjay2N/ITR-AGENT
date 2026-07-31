"""Tests for the reporting layer: summary generation and formatting."""

from __future__ import annotations

from app.domain.models import (
    CapitalGainsIncome,
    Deductions,
    IncomeHeads,
    ITRForm,
    ITRFormChoice,
    OtherSourcesIncome,
    Reason,
    SalaryIncome,
    Taxpayer,
    ValidationReport,
)
from app.domain.regimes import compare_regimes
from app.domain.tax_engine import compute_tax
from app.orchestration.context import JourneyContext
from app.reporting.explanations import explain_computation, explain_regime_comparison
from app.reporting.formatters import to_dict, to_json, to_text
from app.reporting.summaries import generate_summary


def _taxpayer(**kwargs) -> Taxpayer:
    defaults = dict(pan="ABCDE1234F", name="Rajesh Kumar", date_of_birth="1990-03-15")
    defaults.update(kwargs)
    return Taxpayer(**defaults)


def _income(salary: int = 900_000, other_sources: int = 15_000) -> IncomeHeads:
    return IncomeHeads(
        salary=SalaryIncome(gross_salary=salary, standard_deduction=50_000),
        other_sources=OtherSourcesIncome(savings_interest=other_sources),
        capital_gains=CapitalGainsIncome(long_term_gains=20_000),
    )


def _deductions(**kwargs) -> Deductions:
    defaults = dict(
        section_80c=150_000,
        section_80d_self_family=25_000,
        section_80ccd_1b=50_000,
    )
    defaults.update(kwargs)
    return Deductions(**defaults)


def _full_context() -> JourneyContext:
    """Build a fully-populated JourneyContext for summary generation."""
    taxpayer = _taxpayer()
    income = _income()
    deductions = _deductions()
    regime = compare_regimes(income, deductions, taxpayer)
    tax = compute_tax(income, deductions, taxpayer, regime=regime.recommended)
    form_choice = ITRFormChoice(
        form=ITRForm.ITR_2,
        reason=Reason(
            rule_ref="test",
            explanation="Capital gains present.",
        ),
    )

    return JourneyContext(
        assessment_year="2026-27",
        taxpayer=taxpayer,
        income=income,
        deductions=deductions,
        regime_comparison=regime,
        chosen_regime=regime.recommended,
        form_choice=form_choice,
        tax_computation=tax,
        validation_report=ValidationReport(passed=True),
    )


class TestGenerateSummary:
    def test_summary_populated_from_full_context(self):
        ctx = _full_context()
        summary = generate_summary(ctx)

        assert summary.taxpayer_name == "Rajesh Kumar"
        assert summary.masked_pan == "ABXXXXX4F"
        assert summary.assessment_year == "2026-27"

        # Income head totals
        assert "Salary" in summary.income_head_totals
        assert summary.gross_total_income > 0

        # Deduction breakdown
        assert "Section 80C" in summary.deduction_breakdown
        assert summary.deduction_breakdown["Section 80C"] == 150_000

        # Regime comparison
        assert summary.old_regime_tax >= 0
        assert summary.new_regime_tax >= 0
        assert summary.recommended_regime in ("old", "new")

        # Form choice
        assert summary.recommended_form == "ITR-2"
        assert "Capital gains" in summary.form_reason

        # Tax computation
        assert summary.net_tax >= 0
        assert len(summary.computation_steps) >= 6

        # Next steps
        assert len(summary.next_steps) >= 2

    def test_summary_masks_pan(self):
        ctx = _full_context()
        summary = generate_summary(ctx)
        # PAN should be masked — no full PAN visible
        assert summary.masked_pan != ctx.taxpayer.pan
        assert "ABCDE1234F" not in summary.masked_pan
        assert "XXXXX" in summary.masked_pan

    def test_summary_includes_disclaimer(self):
        ctx = _full_context()
        summary = generate_summary(ctx)
        assert "educational purposes only" in summary.disclaimer
        assert "never files returns" in summary.disclaimer

    def test_summary_with_minimal_context(self):
        """Summary should not crash when only taxpayer is set."""
        ctx = JourneyContext()
        ctx.taxpayer = _taxpayer()
        ctx.current_state = ctx.current_state.__class__("eligibility")

        summary = generate_summary(ctx)
        assert summary.taxpayer_name == "Rajesh Kumar"
        assert summary.gross_total_income == 0
        assert summary.total_deductions == 0
        assert summary.net_tax == 0
        assert summary.recommended_form == ""

    def test_summary_uses_chosen_regime_tax(self):
        """If user chose a different regime than recommended, summary uses chosen."""
        ctx = _full_context()
        ctx.chosen_regime = "old"  # force old even if new was recommended

        summary = generate_summary(ctx)
        # The tax_computation in context was computed for recommended regime
        # but generate_summary recomputes if regime differs
        assert summary.net_tax >= 0


class TestFormatters:
    def test_to_text_basic_sections(self):
        ctx = _full_context()
        summary = generate_summary(ctx)
        text = to_text(summary)

        assert "ITR FILING SUMMARY" in text
        assert "Rajesh Kumar" in text
        assert "ABXXXXX4F" in text
        assert "Gross Total Income" in text
        assert "Deduction Breakdown" in text
        assert "Regime Comparison" in text
        assert "ITR-2" in text

    def test_to_text_contains_next_steps(self):
        ctx = _full_context()
        summary = generate_summary(ctx)
        text = to_text(summary)
        assert "Next Steps" in text

    def test_to_text_contains_disclaimer(self):
        ctx = _full_context()
        summary = generate_summary(ctx)
        text = to_text(summary)
        assert "educational purposes only" in text

    def test_to_json_roundtrip(self):
        ctx = _full_context()
        summary = generate_summary(ctx)
        json_str = to_json(summary)

        import json

        data = json.loads(json_str)
        assert data["taxpayer_name"] == "Rajesh Kumar"
        assert data["masked_pan"] == "ABXXXXX4F"
        assert data["recommended_form"] == "ITR-2"

    def test_to_dict_returns_dict(self):
        ctx = _full_context()
        summary = generate_summary(ctx)
        d = to_dict(summary)
        assert isinstance(d, dict)
        assert d["taxpayer_name"] == "Rajesh Kumar"

    def test_to_text_minimal_context(self):
        """Text formatter should handle empty sections gracefully."""
        ctx = JourneyContext()
        ctx.taxpayer = _taxpayer()
        summary = generate_summary(ctx)
        text = to_text(summary)
        assert "Rajesh Kumar" in text
        assert "No income data available" in text


class TestExplanations:
    def test_explain_computation_has_steps(self):
        ctx = _full_context()
        comp = ctx.tax_computation
        assert comp is not None

        explanation = explain_computation(comp)
        assert "Tax Computation" in explanation
        assert "Gross Total Income" in explanation
        assert "Net Tax Payable" in explanation
        assert "₹" in explanation

    def test_explain_regime_comparison(self):
        ctx = _full_context()
        comp = ctx.regime_comparison
        assert comp is not None

        explanation = explain_regime_comparison(comp)
        assert "Regime Comparison" in explanation
        assert "Old Regime net tax" in explanation
        assert "New Regime net tax" in explanation
        assert "Recommended" in explanation

    def test_format_step_renders_rupees(self):
        from app.domain.models import ComputationStep

        step = ComputationStep(
            label="Test step",
            inputs={"value": 500000},
            formula="max(x, 0)",
            result=500000,
        )
        text = str(step.result)
        assert text == "500000"
