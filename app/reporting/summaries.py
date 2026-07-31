"""Filing summary generation: aggregates all journey data into a FilingSummary.

Called by Journey.generate_summary() at the final step of the FSM.
"""

from __future__ import annotations

from app.domain.models import ComputationStep, FilingSummary, Rupee
from app.orchestration.context import JourneyContext


def _income_head_totals(context: JourneyContext) -> dict[str, Rupee]:
    """Build a per-head income breakdown from the classified IncomeHeads."""
    income = context.income
    if income is None:
        return {}

    salary = income.gross_salary_income("old", standard_deduction=0)
    return {
        "Salary": salary,
        "House Property": income.house_property.taxable,
        "Business": income.business.profit + income.business.presumptive_profit_44ad,
        "Capital Gains": income.capital_gains.short_term_gains
        + income.capital_gains.long_term_gains,
        "Other Sources": income.other_sources.total,
    }


def _deduction_breakdown(context: JourneyContext) -> dict[str, Rupee]:
    """Produce a human-readable deduction breakdown from Deductions model."""
    deductions = context.deductions
    if deductions is None:
        return {}

    labels = {
        "section_80c": "Section 80C",
        "section_80d_self_family": "Section 80D (self & family)",
        "section_80d_parents": "Section 80D (parents)",
        "section_80g": "Section 80G",
        "section_80ccd_1b": "Section 80CCD(1B)",
        "section_80ccd_2": "Section 80CCD(2)",
        "section_24b_home_loan_interest": "Section 24(b)",
        "section_80ee": "Section 80EE",
        "section_80eea": "Section 80EEA",
        "section_80tta": "Section 80TTA",
        "section_80ttb": "Section 80TTB",
        "section_80u": "Section 80U",
    }

    dump = deductions.model_dump()
    result: dict[str, Rupee] = {}
    for k, v in dump.items():
        if isinstance(v, (int, float)) and v > 0:
            label = labels[k] if k in labels else k
            result[label] = int(v)
    return result


def _missing_docs(context: JourneyContext) -> list[str]:
    """Extract human-readable missing-document descriptions from the validation report."""
    if context.validation_report is None:
        return []
    return [
        f"{d.document_type}: {d.description} ({d.reason})"
        for d in context.validation_report.missing_documents
    ]


def _next_steps(context: JourneyContext) -> list[str]:
    """Generate actionable next steps based on the current state of the journey."""
    steps: list[str] = []

    if context.regime_comparison is not None:
        rec = context.regime_comparison.recommended
        steps.append(
            f"Choose the {'old' if rec == 'old' else 'new'} regime (recommended) "
            f"or override based on your preference."
        )

    if context.form_choice is not None:
        form = context.form_choice.form.value
        steps.append(f"Download ITR-{form.split('-')[1]} from the income tax portal.")
        steps.append(
            "Enter the values below exactly as computed; cross-check with your "
            "Form 16 and bank statements."
        )

    missing = _missing_docs(context)
    if missing:
        steps.append(f"Gather {len(missing)} missing supporting document(s) listed below.")

    steps.append("Submit your return online via the income tax e-filing portal.")
    return steps


def generate_summary(context: JourneyContext) -> FilingSummary:
    """Generate a complete filing-ready summary from the journey context.

    Pulls data from every populated stage: profile, income, deductions,
    regime comparison, form choice, tax computation, and validation.
    Missing stages are handled gracefully with default/zero values.
    """
    taxpayer = context.taxpayer

    income_totals = _income_head_totals(context)
    gti = sum(income_totals.values()) if income_totals else 0

    ded_breakdown = _deduction_breakdown(context)
    total_deductions = sum(ded_breakdown.values())

    regime = context.regime_comparison
    chosen = context.chosen_regime or (regime.recommended if regime else "old")

    tax_comp = context.tax_computation
    if tax_comp is not None and tax_comp.regime != chosen:
        # Recompute for the actual chosen regime if needed
        from app.domain.tax_engine import compute_tax

        if context.income is not None and context.deductions is not None and taxpayer is not None:
            tax_comp = compute_tax(
                context.income,
                context.deductions,
                taxpayer,
                regime=chosen,  # type: ignore[arg-type]
                assessment_year=context.assessment_year,
            )

    comp_steps: list[ComputationStep] = tax_comp.steps if tax_comp else []

    regime_reasons: list[str] = []
    if regime is not None:
        regime_reasons = [r.explanation for r in regime.reasons]

    form_reason = ""
    if context.form_choice is not None:
        form_reason = context.form_choice.reason.explanation

    return FilingSummary(
        taxpayer_name=taxpayer.name if taxpayer else "",
        masked_pan=taxpayer.masked_pan() if taxpayer else "",
        assessment_year=context.assessment_year,
        income_head_totals=income_totals,
        gross_total_income=gti,
        deduction_breakdown=ded_breakdown,
        total_deductions=total_deductions,
        taxable_income=tax_comp.taxable_income if tax_comp else max(gti - total_deductions, 0),
        old_regime_tax=regime.old.net_tax if regime else 0,
        new_regime_tax=regime.new.net_tax if regime else 0,
        recommended_regime=regime.recommended if regime else chosen,
        regime_savings=regime.savings if regime else 0,
        regime_reasons=regime_reasons,
        recommended_form=context.form_choice.form.value if context.form_choice else "",
        form_reason=form_reason,
        income_tax=tax_comp.income_tax if tax_comp else 0,
        rebate_87a=tax_comp.rebate_87a if tax_comp else 0,
        surcharge=tax_comp.surcharge if tax_comp else 0,
        cess=tax_comp.cess if tax_comp else 0,
        net_tax=tax_comp.net_tax if tax_comp else 0,
        computation_steps=comp_steps,
        missing_documents=_missing_docs(context),
        next_steps=_next_steps(context),
    )
