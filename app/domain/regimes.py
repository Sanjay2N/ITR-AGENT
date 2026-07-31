"""Regime comparison and deduction eligibility rules."""

from __future__ import annotations

from typing import Literal

from app.domain.models import (
    Deductions,
    IncomeHeads,
    RegimeComparison,
    Rupee,
    Taxpayer,
    Reason,
)
from app.domain.tax_engine import compute_tax


def compare_regimes(
    income: IncomeHeads,
    deductions: Deductions,
    taxpayer: Taxpayer,
    assessment_year: str = "2026-27",
) -> RegimeComparison:
    """Compare old vs new tax regime and recommend the cheaper one.

    The recommendation is purely based on net tax liability.
    All reasons are generated deterministically from the computation steps.
    """
    old_comp = compute_tax(
        income, deductions, taxpayer, regime="old", assessment_year=assessment_year
    )
    new_comp = compute_tax(
        income, deductions, taxpayer, regime="new", assessment_year=assessment_year
    )

    savings = new_comp.net_tax - old_comp.net_tax  # positive = old is cheaper

    if old_comp.net_tax < new_comp.net_tax:
        recommended = "old"
        saving_amount = new_comp.net_tax - old_comp.net_tax
    elif new_comp.net_tax < old_comp.net_tax:
        recommended = "new"
        saving_amount = old_comp.net_tax - new_comp.net_tax
    else:
        recommended = "old"  # tie goes to old regime (more deductions available)
        saving_amount = 0

    reasons: list[Reason] = []

    # Reason 1: Primary comparison
    reasons.append(
        Reason(
            rule_ref="§115BAC-regime-choice",
            explanation=(
                f"Old regime tax: ₹{old_comp.net_tax:,}. New regime tax: ₹{new_comp.net_tax:,}. "
                f"Recommended: {'old' if recommended == 'old' else 'new'} regime "
                f"(saves ₹{saving_amount:,} annually)."
            ),
            severity="info",
        )
    )

    # Reason 2: Deduction impact
    old_deductions = sum(
        v for v in deductions.model_dump().values() if isinstance(v, (int, float)) and v > 0
    )
    new_regime_deductions = deductions.section_80ccd_2  # only 80CCD(2) allowed in new regime

    if old_deductions > 0:
        reasons.append(
            Reason(
                rule_ref="Chapter-VIA-A",
                explanation=(
                    f"You claimed ₹{old_deductions:,} in deductions. "
                    f"Under the old regime, {len([d for d in deductions.model_dump().values() if d > 0])} "
                    f"sections are eligible. Under the new regime, only §80CCD(2) "
                    f"(Employer NPS: ₹{new_regime_deductions:,}) is allowed. "
                    f"The new regime compensates via lower slab rates and a higher standard deduction."
                ),
                severity="info",
            )
        )

    # Reason 3: HRA exemption
    if income.salary.allowances_taxable > 0:
        reasons.append(
            Reason(
                rule_ref="HRA-exemption",
                explanation=(
                    "HRA exemption is available under the old regime but NOT under the new regime (§115BAC). "
                    f"Taxable allowances: ₹{income.salary.allowances_taxable:,}."
                ),
                severity="info",
            )
        )

    if recommended == "new":
        reasons.append(
            Reason(
                rule_ref="new-regime-benefit",
                explanation=(
                    "The new regime offers lower tax rates for incomes up to ₹12 lakh "
                    "(full rebate under §87A) and reduced rates across all brackets."
                ),
                severity="info",
            )
        )

    return RegimeComparison(
        old=old_comp,
        new=new_comp,
        recommended=recommended,
        savings=savings,
        reasons=reasons,
    )


def eligible_deductions_for_regime(
    deductions: Deductions, regime: Literal["old", "new"]
) -> dict[str, Rupee]:
    """Return only deductions eligible under the given regime (before capping)."""
    dump = deductions.model_dump()
    if regime == "old":
        return dump
    # New regime: only §80CCD(2) employer NPS, §80JJAA, §80LA
    new_regime_allowed = {"section_80ccd_2"}
    return {k: v for k, v in dump.items() if k in new_regime_allowed}
