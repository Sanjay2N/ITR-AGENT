"""Plain-language explanation generators for tax computation steps.

Converts structured ComputationStep objects into human-readable explanations.
"""

from __future__ import annotations

from app.domain.models import ComputationStep, RegimeComparison, TaxComputation


def _format_rupees(amount: int) -> str:
    """Format an integer rupee amount with ₹ symbol and thousands separators."""
    return f"₹{amount:,}"


def format_step(step: ComputationStep, index: int) -> str:
    """Render a single computation step as a plain-language explanation."""
    lines: list[str] = [f"Step {index}: {step.label}"]

    if step.inputs:
        parts = []
        for key, value in step.inputs.items():
            if isinstance(value, (int, float)):
                parts.append(f"{key} = {_format_rupees(int(value))}")
            else:
                parts.append(f"{key} = {value}")
        lines.append(f"  Inputs: {', '.join(parts)}")

    lines.append(f"  Formula: {step.formula}")
    lines.append(f"  Result: {_format_rupees(step.result)}")
    return "\n".join(lines)


def explain_computation(comp: TaxComputation) -> str:
    """Generate a full step-by-step explanation of a TaxComputation."""
    regime_name = "Old Regime (AY 2026-27)" if comp.regime == "old" else "New Regime (§115BAC)"
    parts = [
        f"=== Tax Computation: {regime_name} ===",
        f"Gross Total Income: {_format_rupees(comp.gross_total_income)}",
        f"Total Deductions: {_format_rupees(comp.total_deductions)}",
        f"Taxable Income: {_format_rupees(comp.taxable_income)}",
        "",
        "--- Computation Steps ---",
    ]

    for i, step in enumerate(comp.steps, 1):
        parts.append(format_step(step, i))

    parts.extend(
        [
            "",
            "--- Final Breakdown ---",
            f"Income Tax (before rebate): {_format_rupees(comp.income_tax)}",
            f"Rebate under §87A: {_format_rupees(comp.rebate_87a)}",
            f"Surcharge: {_format_rupees(comp.surcharge)}",
            f"Health & Education Cess (4%): {_format_rupees(comp.cess)}",
            f"Net Tax Payable: {_format_rupees(comp.net_tax)}",
        ]
    )
    return "\n".join(parts)


def explain_regime_comparison(comp: RegimeComparison) -> str:
    """Explain the old vs new regime comparison in plain language."""
    parts = [
        "=== Regime Comparison ===",
        f"Old Regime net tax: {_format_rupees(comp.old.net_tax)}",
        f"New Regime net tax: {_format_rupees(comp.new.net_tax)}",
        f"Recommended: {comp.recommended.title()} Regime",
    ]
    if comp.savings != 0:
        verb = "saving" if comp.savings > 0 else "additional"
        parts.append(
            f"Potential {verb} by choosing recommended regime: {_format_rupees(abs(comp.savings))}"
        )
    if comp.reasons:
        parts.append("")
        parts.append("--- Reasons ---")
        for reason in comp.reasons:
            parts.append(f"[{reason.rule_ref}] {reason.explanation}")
    return "\n".join(parts)
