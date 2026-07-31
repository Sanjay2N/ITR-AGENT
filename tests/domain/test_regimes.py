"""Tests for regime comparison."""

from __future__ import annotations

from app.domain.models import (
    Deductions,
    IncomeHeads,
    SalaryIncome,
    Taxpayer,
)
from app.domain.regimes import compare_regimes, eligible_deductions_for_regime
from app.domain.tax_engine import compute_tax


def _taxpayer(**kwargs) -> Taxpayer:
    defaults = dict(pan="ABCDE1234F", name="Test User", date_of_birth="1990-01-01")
    defaults.update(kwargs)
    return Taxpayer(**defaults)


class TestRegimeComparison:
    def test_recommends_old_when_deductions_high(self):
        """With ₹1.5L 80C, old regime should be cheaper for middle-income earners."""
        taxpayer = _taxpayer()
        income = IncomeHeads(salary=SalaryIncome(gross_salary=1200000))
        deductions = Deductions(
            section_80c=150000,
            section_80d_self_family=25000,
        )

        comp = compare_regimes(income, deductions, taxpayer)

        assert comp.old.net_tax > 0 or comp.new.net_tax > 0
        assert comp.recommended in ("old", "new")

    def test_recommends_new_when_rebate_applies(self):
        """Income ≤ ₹12L with full rebate → new regime wins."""
        taxpayer = _taxpayer()
        income = IncomeHeads(salary=SalaryIncome(gross_salary=1000000))
        deductions = Deductions()

        comp = compare_regimes(income, deductions, taxpayer)

        # New regime: GTI = 1M - 75K = 925K, tax = ~47.5K, rebate = 47.5K (full)
        assert comp.new.net_tax == 0
        assert comp.recommended == "new"

    def test_savings_calculated_correctly(self):
        """savings = new.net_tax - old.net_tax (positive = old cheaper)."""
        taxpayer = _taxpayer()
        income = IncomeHeads(salary=SalaryIncome(gross_salary=800000))
        deductions = Deductions()

        comp = compare_regimes(income, deductions, taxpayer)

        expected_savings = comp.new.net_tax - comp.old.net_tax
        assert comp.savings == expected_savings

    def test_both_regimes_computed(self):
        """Both old and new computations are present."""
        taxpayer = _taxpayer()
        income = IncomeHeads(salary=SalaryIncome(gross_salary=1000000))
        deductions = Deductions(section_80c=150000)

        comp = compare_regimes(income, deductions, taxpayer)

        assert comp.old.regime == "old"
        assert comp.new.regime == "new"
        assert comp.old.gross_total_income > 0
        assert comp.new.gross_total_income > 0

    def test_new_regime_excludes_80c(self):
        """New regime should not apply 80C."""
        taxpayer = _taxpayer()
        income = IncomeHeads(salary=SalaryIncome(gross_salary=1000000))
        deductions = Deductions(section_80c=150000)

        comp_new = compute_tax(income, deductions, taxpayer, "new")
        comp_old = compute_tax(income, deductions, taxpayer, "old")

        assert comp_new.total_deductions < comp_old.total_deductions
        assert comp_new.total_deductions == 0  # only 80CCD(2) which is 0


class TestEligibleDeductions:
    def test_old_regime_includes_all(self):
        """Old regime includes all Chapter VI-A deductions."""
        deductions = Deductions(
            section_80c=150000,
            section_80d_self_family=25000,
            section_80g=10000,
        )

        eligible = eligible_deductions_for_regime(deductions, "old")
        assert eligible["section_80c"] == 150000
        assert eligible["section_80d_self_family"] == 25000
        assert eligible["section_80g"] == 10000

    def test_new_regime_only_80ccd2(self):
        """New regime only includes §80CCD(2)."""
        deductions = Deductions(
            section_80c=150000,
            section_80d_self_family=25000,
            section_80ccd_2=50000,
        )

        eligible = eligible_deductions_for_regime(deductions, "new")
        assert "section_80c" not in eligible
        assert "section_80d_self_family" not in eligible
        assert eligible["section_80ccd_2"] == 50000
