"""Deterministic ITR form selection based on taxpayer profile and income heads.

Reference: Income Tax Rules, 2002 — ITR form applicability.
Rules are encoded as a decision tree evaluated top-down.
"""

from __future__ import annotations

from app.domain.models import (
    Deductions,
    ITRForm,
    ITRFormChoice,
    IncomeHeads,
    Reason,
    Taxpayer,
)


def select_form(
    taxpayer: Taxpayer,
    income: IncomeHeads,
    deductions: Deductions,
) -> ITRFormChoice:
    """Select the appropriate ITR form based on taxpayer profile and income.

    Decision tree (simplified):
    1. HUF filing status → ITR-5
    2. Business income (non-presumptive) → ITR-3
    3. Capital gains present → ITR-2
    4. House property loss → ITR-2
    5. Presumptive business + income ≤ ₹50L → ITR-4 (if no CG, no HP loss)
    6. Salaried only, income ≤ ₹50L, no CG, no HP loss → ITR-1
    7. Otherwise → ITR-2 (catch-all)
    """
    alternatives: list[tuple[ITRForm, str]] = []

    has_salary = income.salary.gross_salary > 0
    has_house_property = (
        income.house_property.rent_received > 0 or income.house_property.home_loan_interest > 0
    )
    has_capital_gains = (
        income.capital_gains.short_term_gains > 0 or income.capital_gains.long_term_gains > 0
    )
    has_business = income.business.profit > 0 or income.business.presumptive_profit_44ad > 0
    is_presumptive = income.business.presumptive_profit_44ad > 0 and income.business.profit == 0
    has_hp_loss = income.house_property.taxable < 0

    gross_income = income.gross_total_income("old")
    has_significant_income = gross_income > 50_00_000

    # ITR-5: HUF, AOP, BOI
    if taxpayer.filing_status == "huf":
        return ITRFormChoice(
            form=ITRForm.ITR_5,
            reason=Reason(
                rule_ref="ITR-5-HUF",
                explanation="HUF filing status → ITR-5 (for persons other than companies).",
                severity="info",
            ),
            alternatives=alternatives,
        )

    # ITR-3: Non-presumptive business income
    if has_business and not is_presumptive:
        reason = Reason(
            rule_ref="ITR-3-business",
            explanation="Business or profession income (non-presumptive) requires ITR-3.",
            severity="info",
        )
        if has_capital_gains:
            reason = Reason(
                rule_ref="ITR-3-business+CG",
                explanation="Business/profession income + capital gains → ITR-3.",
                severity="info",
            )
        return ITRFormChoice(
            form=ITRForm.ITR_3,
            reason=reason,
            alternatives=alternatives,
        )

    # ITR-3: Presumptive business + capital gains (ITR-4 doesn't support CG)
    if is_presumptive and has_capital_gains:
        return ITRFormChoice(
            form=ITRForm.ITR_3,
            reason=Reason(
                rule_ref="ITR-3-presumptive+CG",
                explanation="Presumptive business income + capital gains → ITR-3 (ITR-4 does not support CG).",
                severity="info",
            ),
            alternatives=alternatives,
        )

    # ITR-4: Presumptive business, income ≤ ₹50L
    if is_presumptive and not has_significant_income:
        if not has_hp_loss:
            return ITRFormChoice(
                form=ITRForm.ITR_4,
                reason=Reason(
                    rule_ref="ITR-4-presumptive",
                    explanation=(
                        "Presumptive business income (§44AD/44ADA/44AE) "
                        "with income ≤ ₹50L → ITR-4 (Sugam)."
                    ),
                    severity="info",
                ),
                alternatives=alternatives,
            )
        alternatives.append((ITRForm.ITR_4, "Can use ITR-4 if no house property loss"))

    # ITR-2: Capital gains present (ITR-1 doesn't support CG)
    if has_capital_gains:
        return ITRFormChoice(
            form=ITRForm.ITR_2,
            reason=Reason(
                rule_ref="ITR-2-capital-gains",
                explanation=(
                    "Capital gains income requires ITR-2 (ITR-1 does not support capital gains)."
                ),
                severity="info",
            ),
            alternatives=alternatives,
        )

    # ITR-2: House property loss (ITR-1 doesn't support loss set-off)
    if has_hp_loss:
        return ITRFormChoice(
            form=ITRForm.ITR_2,
            reason=Reason(
                rule_ref="ITR-2-house-property",
                explanation=(
                    "House property loss requires ITR-2 (ITR-1 does not support loss set-off)."
                ),
                severity="info",
            ),
            alternatives=alternatives,
        )

    # If significant income (>₹50L) → ITR-2 (ITR-1 capped at ₹50L)
    if has_significant_income:
        alternatives.append((ITRForm.ITR_1, "ITR-1 not allowed for income > ₹50L"))

    # Simple salaried case → ITR-1
    if has_salary and not has_capital_gains and not has_hp_loss and not has_significant_income:
        return ITRFormChoice(
            form=ITRForm.ITR_1,
            reason=Reason(
                rule_ref="ITR-1-salaried",
                explanation=(
                    "Salaried individual with no capital gains, "
                    "no house property loss, income ≤ ₹50L → ITR-1 (Sahaj)."
                ),
                severity="info",
            ),
            alternatives=[(ITRForm.ITR_2, "ITR-2 also works but is longer")],
        )

    # Default: ITR-2 (catch-all for individuals)
    return ITRFormChoice(
        form=ITRForm.ITR_2,
        reason=Reason(
            rule_ref="ITR-2-default",
            explanation="Income profile does not fit ITR-1 criteria → ITR-2.",
            severity="info",
        ),
        alternatives=alternatives,
    )
