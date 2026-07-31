"""Deterministic Indian income tax computation engine.

Every monetary figure is computed here — the LLM never does math.
Each computation step is recorded for full explainability.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.domain.models import (
    ComputationStep,
    Deductions,
    IncomeHeads,
    Rupee,
    TaxComputation,
    Taxpayer,
)
from app.domain.slabs import RegimeDefinition, get_regime, tax_on_slabbed_amount

# Deduction caps (per ITD rules for AY 2026-27)
CAP_80C = 150_000
CAP_80CCD_1B = 50_000
CAP_80D_SELF_FAMILY = 100_000
CAP_80D_SELF_FAMILY_SENIOR = 125_000
CAP_80D_PARENTS = 25_000
CAP_80D_PARENTS_SENIOR = 50_000
CAP_80TTA = 10_000
CAP_80TTB = 50_000
CAP_80EEA = 150_000
CAP_80U_GENERAL = 75_000
CAP_80U_SEVERE = 125_000
CAP_24B_SELF_OCCUPIED = 200_000


@dataclass
class _GTIResult:
    total: Rupee
    steps: list[ComputationStep]


def _apply_deduction_caps(deductions: Deductions, taxpayer: Taxpayer) -> dict[str, Rupee]:
    """Apply statutory caps to each deduction section."""
    is_senior = taxpayer.is_senior_citizen or taxpayer.is_super_senior_citizen

    capped: dict[str, Rupee] = {
        "section_80c": min(deductions.section_80c, CAP_80C),
        "section_80d_self_family": min(
            deductions.section_80d_self_family,
            CAP_80D_SELF_FAMILY_SENIOR if is_senior else CAP_80D_SELF_FAMILY,
        ),
        "section_80d_parents": min(
            deductions.section_80d_parents,
            CAP_80D_PARENTS_SENIOR if is_senior else CAP_80D_PARENTS,
        ),
        "section_80g": deductions.section_80g,
        "section_80ccd_1b": min(deductions.section_80ccd_1b, CAP_80CCD_1B),
        "section_80ccd_2": deductions.section_80ccd_2,
        # §24(b) is handled through HousePropertyIncome.taxable(), NOT as a Chapter VI-A deduction.
        # Kept here for provenance but excluded from total_deductions.
        "section_24b_home_loan_interest": min(
            deductions.section_24b_home_loan_interest, CAP_24B_SELF_OCCUPIED
        ),
        "section_80ee": deductions.section_80ee,
        "section_80eea": min(deductions.section_80eea, CAP_80EEA),
        "section_80tta": min(deductions.section_80tta, CAP_80TTA) if not is_senior else 0,
        "section_80ttb": min(deductions.section_80ttb, CAP_80TTB) if is_senior else 0,
        "section_80u": min(
            deductions.section_80u, CAP_80U_SEVERE if is_senior else CAP_80U_GENERAL
        ),
    }
    return capped


# §24(b) home loan interest is deducted via HousePropertyIncome.taxable(),
# not as a Chapter VI-A deduction. Excluded from total_deductions to prevent double counting.
CHAPTER_VIA_DEDUCTIONS = frozenset(
    {
        "section_80c",
        "section_80d_self_family",
        "section_80d_parents",
        "section_80g",
        "section_80ccd_1b",
        "section_80ccd_2",
        "section_80ee",
        "section_80eea",
        "section_80tta",
        "section_80ttb",
        "section_80u",
    }
)


def _regime_eligible_deductions(
    capped: dict[str, Rupee], regime_def: RegimeDefinition
) -> dict[str, Rupee]:
    """Filter deductions to only those eligible under the given regime.

    New regime (§115BAC) only allows: §80CCD(2) employer NPS, §80JJAA, §80LA.
    All other Chapter VI-A deductions are disallowed.
    §24(b) is excluded — it is applied through house property income computation.
    """
    new_regime_allowed = {"section_80ccd_2"}
    if regime_def.regime == "new":
        return {k: v for k, v in capped.items() if k in new_regime_allowed}
    return {k: v for k, v in capped.items() if k in CHAPTER_VIA_DEDUCTIONS}


def _surcharge(tax: Rupee, taxable_income: Rupee, regime_def: RegimeDefinition) -> Rupee:
    """Compute surcharge based on taxable income bands."""
    rate = 0.0
    for threshold, slab_rate in sorted(regime_def.surcharge_rates.items()):
        if taxable_income > threshold:
            rate = slab_rate
    surcharge = int(tax * rate / 100) if rate > 0 else 0
    return surcharge


def compute_tax(
    income: IncomeHeads,
    deductions: Deductions,
    taxpayer: Taxpayer,
    regime: Literal["old", "new"],
    assessment_year: str = "2026-27",
) -> TaxComputation:
    """Deterministic tax computation engine.

    Returns a TaxComputation with step-by-step breakdown for full explainability.
    Every figure is computed deterministically; the LLM never does math.

    Parameters
    ----------
    income : IncomeHeads
        All income grouped by the five heads.
    deductions : Deductions
        Chapter VI-A and other deduction amounts (pre-cap).
    taxpayer : Taxpayer
        Used for senior citizen status (affects 80D caps, 80U caps).
    regime : Literal["old", "new"]
        Which tax regime to apply.
    assessment_year : str
        Which year's rules to use (defaults to 2026-27).

    Returns
    -------
    TaxComputation
        Complete computation with step-by-step explanation.
    """
    if regime not in ("old", "new"):
        raise ValueError(f"Invalid regime: {regime}. Must be 'old' or 'new'.")

    regime_def = get_regime(assessment_year, regime)
    steps: list[ComputationStep] = []

    # Step 1: Compute Gross Total Income (GTI)
    standard_deduction = regime_def.standard_deduction if income.salary.gross_salary > 0 else 0

    gti_result = _compute_gti(income, standard_deduction, regime)
    steps.extend(gti_result.steps)
    gti = gti_result.total

    # Step 2: Apply deductions (with caps, filtered by regime)
    capped = _apply_deduction_caps(deductions, taxpayer)
    eligible = _regime_eligible_deductions(capped, regime_def)
    total_deductions = sum(eligible.values())

    steps.append(
        ComputationStep(
            label="Total deductions applied",
            inputs={k: v for k, v in eligible.items() if v > 0},
            formula="sum(eligible deductions after caps)",
            result=total_deductions,
        )
    )

    # Step 3: Taxable income
    taxable_income = max(gti - total_deductions, 0)
    steps.append(
        ComputationStep(
            label="Taxable income",
            inputs={"gross_total_income": gti, "total_deductions": total_deductions},
            formula="GTI - total_deductions (clamped >= 0)",
            result=taxable_income,
        )
    )

    # Step 4: Income tax (slab computation)
    slab_tax, slab_breakdown = tax_on_slabbed_amount(taxable_income, regime_def.slabs)
    slab_inputs: dict[str, str | int] = {}
    for slab, tax_in_slab in slab_breakdown:
        upper = slab.upper if slab.upper is not None else "∞"
        slab_inputs[f"slab ₹{slab.lower:,}-{upper}"] = tax_in_slab
    steps.append(
        ComputationStep(
            label="Income tax (slab computation)",
            inputs=slab_inputs,
            formula="sum(slab_rate × amount_in_slab)",
            result=slab_tax,
        )
    )

    # Step 5: §87A Rebate
    if taxable_income <= regime_def.rebate_87a_limit:
        if regime_def.rebate_87a_cap == 0:
            rebate = slab_tax  # full rebate in new regime
        else:
            rebate = min(slab_tax, regime_def.rebate_87a_cap)
    else:
        rebate = 0

    rebate_cap_str = (
        "full_rebate" if regime_def.rebate_87a_cap == 0 else f"₹{regime_def.rebate_87a_cap:,}"
    )
    steps.append(
        ComputationStep(
            label="Rebate under section 87A",
            inputs={
                "taxable_income": taxable_income,
                "limit": regime_def.rebate_87a_limit,
                "cap": rebate_cap_str,
            },
            formula="min(tax, cap) if income <= limit else 0",
            result=rebate,
        )
    )

    tax_after_rebate = slab_tax - rebate

    # Step 6: Surcharge
    surcharge = _surcharge(tax_after_rebate, taxable_income, regime_def)
    surcharge_bands = {str(k): f"{v}%" for k, v in sorted(regime_def.surcharge_rates.items())}
    steps.append(
        ComputationStep(
            label="Surcharge",
            inputs={
                "tax_after_rebate": tax_after_rebate,
                "taxable_income": taxable_income,
                "surcharge_bands": surcharge_bands,
            },
            formula="tax_after_rebate × surcharge_rate(%)",
            result=surcharge,
        )
    )

    # Step 7: Health & Education Cess (4%)
    cess = int((tax_after_rebate + surcharge) * regime_def.cess_percent / 100)
    steps.append(
        ComputationStep(
            label="Health & Education Cess (4%)",
            inputs={"tax_after_rebate": tax_after_rebate, "surcharge": surcharge},
            formula="(tax_after_rebate + surcharge) × 4%",
            result=cess,
        )
    )

    # Step 8: Net tax
    net_tax = tax_after_rebate + surcharge + cess

    return TaxComputation(
        regime=regime,
        gross_total_income=gti,
        total_deductions=total_deductions,
        taxable_income=taxable_income,
        income_tax=slab_tax,
        rebate_87a=rebate,
        surcharge=surcharge,
        cess=cess,
        net_tax=net_tax,
        steps=steps,
    )


def _compute_gti(
    income: IncomeHeads, standard_deduction: Rupee, regime: Literal["old", "new"]
) -> _GTIResult:
    """Compute Gross Total Income with detailed steps."""
    steps: list[ComputationStep] = []

    # Salary head
    gross_salary = income.salary.gross_salary
    allowances = income.salary.allowances_taxable
    perquisites = income.salary.perquisites_taxable
    profit_in_lieu = income.salary.profit_in_lieu
    professional_tax = income.salary.professional_tax

    salary_gross = gross_salary + allowances + perquisites + profit_in_lieu
    steps.append(
        ComputationStep(
            label="Gross salary (total)",
            inputs={
                "gross_salary": gross_salary,
                "allowances_taxable": allowances,
                "perquisites_taxable": perquisites,
                "profit_in_lieu": profit_in_lieu,
            },
            formula="gross_salary + allowances + perquisites + profit_in_lieu",
            result=salary_gross,
        )
    )

    salary_taxable = max(salary_gross - standard_deduction - professional_tax, 0)
    steps.append(
        ComputationStep(
            label=f"Taxable salary income ({regime} regime)",
            inputs={
                "salary_gross": salary_gross,
                "standard_deduction": standard_deduction,
                "professional_tax": professional_tax,
            },
            formula=f"max(gross_salary - {standard_deduction} - professional_tax, 0)",
            result=salary_taxable,
        )
    )

    # House property
    hp_taxable = income.house_property.taxable
    steps.append(
        ComputationStep(
            label="House property income/loss",
            inputs={
                "rent_received": income.house_property.rent_received,
                "municipal_taxes": income.house_property.municipal_taxes,
                "home_loan_interest": income.house_property.home_loan_interest,
                "let_out": income.house_property.let_out,
            },
            formula="self-occupied: -min(interest, ₹200,000); let-out: max(AV×0.7 - interest, -₹200,000)",
            result=hp_taxable,
        )
    )

    # Business/profession
    business_profit = income.business.profit + income.business.presumptive_profit_44ad
    if business_profit > 0:
        steps.append(
            ComputationStep(
                label="Business/profession income",
                inputs={
                    "profit": income.business.profit,
                    "presumptive_44ad": income.business.presumptive_profit_44ad,
                },
                formula="profit + presumptive_profit_44ad",
                result=business_profit,
            )
        )

    # Capital gains
    cg_total = income.capital_gains.short_term_gains + income.capital_gains.long_term_gains
    if cg_total > 0:
        steps.append(
            ComputationStep(
                label="Capital gains income",
                inputs={
                    "stcg": income.capital_gains.short_term_gains,
                    "ltcg": income.capital_gains.long_term_gains,
                },
                formula="stcg + ltcg",
                result=cg_total,
            )
        )

    # Other sources
    os_total = income.other_sources.total
    if os_total > 0:
        steps.append(
            ComputationStep(
                label="Other sources income",
                inputs=income.other_sources.model_dump(),
                formula="savings_interest + fd_interest + other_interest + dividend",
                result=os_total,
            )
        )

    gti = salary_taxable + hp_taxable + business_profit + cg_total + os_total
    gti = max(gti, 0)

    steps.append(
        ComputationStep(
            label="Gross Total Income (GTI)",
            inputs={
                "salary": salary_taxable,
                "house_property": hp_taxable,
                "business": business_profit,
                "capital_gains": cg_total,
                "other_sources": os_total,
            },
            formula="sum of all five income heads",
            result=gti,
        )
    )

    return _GTIResult(total=gti, steps=steps)
