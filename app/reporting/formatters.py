"""Output formatters: serialize FilingSummary to text, JSON, or structured dict."""

from __future__ import annotations

import json

from app.domain.models import FilingSummary


def to_text(summary: FilingSummary) -> str:
    """Format the filing summary as human-readable plain text."""
    lines: list[str] = []

    lines.append("=" * 60)
    lines.append("  ITR FILING SUMMARY — AY 2026-27")
    lines.append("=" * 60)
    lines.append("")

    # Taxpayer profile
    lines.append("Taxpayer:")
    lines.append(f"  Name:   {summary.taxpayer_name}")
    lines.append(f"  PAN:    {summary.masked_pan}")
    lines.append(f"  AY:     {summary.assessment_year}")
    lines.append("")

    # Income breakdown
    lines.append("Income Breakdown:")
    if summary.income_head_totals:
        for head, amount in summary.income_head_totals.items():
            lines.append(f"  {head}: ₹{amount:,}")
    else:
        lines.append("  No income data available.")
    lines.append(f"  Gross Total Income: ₹{summary.gross_total_income:,}")
    lines.append("")

    # Deduction breakdown
    lines.append("Deduction Breakdown:")
    if summary.deduction_breakdown:
        for label, amount in summary.deduction_breakdown.items():
            lines.append(f"  {label}: ₹{amount:,}")
        lines.append(f"  Total Deductions: ₹{summary.total_deductions:,}")
    else:
        lines.append("  No deductions claimed.")
    lines.append("")

    # Regime comparison
    lines.append("Regime Comparison:")
    lines.append(f"  Old Regime Tax: ₹{summary.old_regime_tax:,}")
    lines.append(f"  New Regime Tax: ₹{summary.new_regime_tax:,}")
    lines.append(f"  Recommended: {summary.recommended_regime.title()} Regime")
    if summary.regime_reasons:
        for reason in summary.regime_reasons:
            lines.append(f"  - {reason}")
    lines.append("")

    # Form recommendation
    if summary.recommended_form:
        lines.append("Form Recommendation:")
        lines.append(f"  ITR Form: {summary.recommended_form}")
        lines.append(f"  Reason: {summary.form_reason}")
        lines.append("")

    # Tax computation
    if summary.net_tax > 0 or summary.computation_steps:
        lines.append("Tax Computation (chosen regime):")
        lines.append(f"  Income Tax:  ₹{summary.income_tax:,}")
        lines.append(f"  Rebate 87A:  ₹{summary.rebate_87a:,}")
        lines.append(f"  Surcharge:   ₹{summary.surcharge:,}")
        lines.append(f"  Cess (4%):   ₹{summary.cess:,}")
        lines.append(f"  Net Tax:     ₹{summary.net_tax:,}")
        if summary.computation_steps:
            lines.append("")
            lines.append("  Step-by-step breakdown:")
            for i, step in enumerate(summary.computation_steps, 1):
                lines.append(f"    {i}. {step.label}: ₹{step.result:,}")
        lines.append("")

    # Missing documents
    if summary.missing_documents:
        lines.append("Missing Documents:")
        for doc in summary.missing_documents:
            lines.append(f"  - {doc}")
        lines.append("")

    # Next steps
    if summary.next_steps:
        lines.append("Next Steps:")
        for i, next_step in enumerate(summary.next_steps, 1):
            lines.append(f"  {i}. {next_step}")
        lines.append("")

    # Disclaimer
    lines.append("Disclaimer:")
    lines.append(f"  {summary.disclaimer}")
    lines.append("")
    lines.append("=" * 60)

    return "\n".join(lines)


def to_json(summary: FilingSummary) -> str:
    """Serialize the filing summary to a JSON string (no PII masking applied)."""
    return json.dumps(summary.model_dump(), indent=2, default=str, ensure_ascii=False)


def to_dict(summary: FilingSummary) -> dict[str, object]:
    """Serialize the filing summary to a plain dict."""
    return summary.model_dump()


def explain_computation_text(summary: FilingSummary) -> str:
    """If the summary carries a TaxComputation or RegimeComparison, produce full explanations.

    This is a convenience method that re-runs the explanation generator on the
    underlying computation objects. The summary itself stores only ComputationStep
    objects; callers needing full explanations should use the formatters module.
    """
    parts: list[str] = []
    if summary.computation_steps:
        parts.append("Computation Steps (plain language):")
        for i, step in enumerate(summary.computation_steps, 1):
            parts.append(f"  {i}. {step.label}")
            parts.append(f"     Formula: {step.formula}")
            parts.append(f"     Result: ₹{step.result:,}")
    return "\n".join(parts)
