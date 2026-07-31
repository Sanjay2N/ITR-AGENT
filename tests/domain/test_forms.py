"""Tests for deterministic ITR form selection."""

from __future__ import annotations

from app.domain.forms import select_form
from app.domain.models import (
    CapitalGainsIncome,
    Deductions,
    IncomeHeads,
    ITRForm,
    SalaryIncome,
    Taxpayer,
    HousePropertyIncome,
    BusinessIncome,
)


def _taxpayer(**kwargs) -> Taxpayer:
    defaults = dict(pan="ABCDE1234F", name="Test User", date_of_birth="1990-01-01")
    defaults.update(kwargs)
    return Taxpayer(**defaults)


def _income(**kwargs) -> IncomeHeads:
    return IncomeHeads(**kwargs)


def _deductions(**kwargs) -> Deductions:
    return Deductions(**kwargs)


class TestFormSelection:
    def test_simple_salaried_itr1(self):
        """Salaried only, no CG, no HP loss, income ≤ 50L → ITR-1."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=800000))
        deductions = _deductions()

        choice = select_form(taxpayer, income, deductions)
        assert choice.form == ITRForm.ITR_1

    def test_capital_gains_itr2(self):
        """Has capital gains → ITR-2."""
        taxpayer = _taxpayer()
        income = _income(
            salary=SalaryIncome(gross_salary=800000),
            capital_gains=CapitalGainsIncome(short_term_gains=50000),
        )
        deductions = _deductions()

        choice = select_form(taxpayer, income, deductions)
        assert choice.form == ITRForm.ITR_2

    def test_house_property_loss_itr2(self):
        """Self-occupied with interest loss → ITR-2."""
        taxpayer = _taxpayer()
        income = _income(
            salary=SalaryIncome(gross_salary=800000),
            house_property=HousePropertyIncome(home_loan_interest=150000, let_out=False),
        )
        deductions = _deductions()

        choice = select_form(taxpayer, income, deductions)
        assert choice.form == ITRForm.ITR_2

    def test_presumptive_business_itr4(self):
        """Presumptive business only, no CG, no HP loss → ITR-4."""
        taxpayer = _taxpayer()
        income = _income(
            business=BusinessIncome(presumptive_profit_44ad=500000),
        )
        deductions = _deductions()

        choice = select_form(taxpayer, income, deductions)
        assert choice.form == ITRForm.ITR_4

    def test_non_presumptive_business_itr3(self):
        """Non-presumptive business income → ITR-3."""
        taxpayer = _taxpayer()
        income = _income(
            business=BusinessIncome(profit=500000),
        )
        deductions = _deductions()

        choice = select_form(taxpayer, income, deductions)
        assert choice.form == ITRForm.ITR_3

    def test_high_income_itr2(self):
        """Income > 50L → ITR-2 (ITR-1 capped at 50L)."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=6000000))
        deductions = _deductions()

        choice = select_form(taxpayer, income, deductions)
        assert choice.form == ITRForm.ITR_2

    def test_huf_itr5(self):
        """HUF filing status → ITR-5."""
        taxpayer = _taxpayer(filing_status="huf")
        income = _income(salary=SalaryIncome(gross_salary=500000))
        deductions = _deductions()

        choice = select_form(taxpayer, income, deductions)
        assert choice.form == ITRForm.ITR_5

    def test_presumptive_with_capital_gains_itr3(self):
        """Presumptive + capital gains → ITR-3 (ITR-4 doesn't support CG)."""
        taxpayer = _taxpayer()
        income = _income(
            business=BusinessIncome(presumptive_profit_44ad=500000),
            capital_gains=CapitalGainsIncome(short_term_gains=30000),
        )
        deductions = _deductions()

        choice = select_form(taxpayer, income, deductions)
        assert choice.form == ITRForm.ITR_3

    def test_choice_has_reason(self):
        """Form choice always includes a reason with rule reference."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=800000))
        deductions = _deductions()

        choice = select_form(taxpayer, income, deductions)
        assert choice.reason.rule_ref is not None
        assert choice.reason.explanation is not None
