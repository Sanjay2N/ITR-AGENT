"""Golden-value unit tests for the tax engine.

These tests use known input/output pairs to ensure the deterministic
computation engine produces correct results for various scenarios.
"""

from __future__ import annotations

import pytest

from app.domain.models import (
    CapitalGainsIncome,
    Deductions,
    IncomeHeads,
    SalaryIncome,
    Taxpayer,
    HousePropertyIncome,
    OtherSourcesIncome,
    BusinessIncome,
)
from app.domain.tax_engine import compute_tax


def _taxpayer(**kwargs) -> Taxpayer:
    defaults = dict(pan="ABCDE1234F", name="Test User", date_of_birth="1990-01-01")
    defaults.update(kwargs)
    return Taxpayer(**defaults)


def _income(**kwargs) -> IncomeHeads:
    defaults = {}
    defaults.update(kwargs)
    return IncomeHeads(**defaults)


def _deductions(**kwargs) -> Deductions:
    defaults = {}
    defaults.update(kwargs)
    return Deductions(**defaults)


class TestTaxEngineOldRegime:
    """Tests for old regime computation."""

    def test_simple_salaried_no_deductions(self):
        """₹500K salary, no deductions → ₹450K taxable, full rebate under §87A."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=500000))
        deductions = _deductions()

        result = compute_tax(income, deductions, taxpayer, "old")

        assert result.gross_total_income == 450_000  # 500K - 50K std ded
        assert result.total_deductions == 0
        assert result.taxable_income == 450_000
        # Slabs: 300K@0%, 150K@5% = 7,500
        assert result.income_tax == 7_500
        # Rebate: taxable 450K ≤ 700K limit → min(7,500, 25,000) = 7,500
        assert result.rebate_87a == 7_500
        assert result.surcharge == 0
        assert result.cess == 0  # 4% of (7,500 - 7,500) + 0 = 0
        assert result.net_tax == 0

    def test_taxable_within_rebate_limit(self):
        """₹600K GTI, ₹0 deductions, taxable after std ded = ₹550K ≤ ₹700K → full rebate."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=600000))
        deductions = _deductions()

        result = compute_tax(income, deductions, taxpayer, "old")

        assert result.taxable_income == 550_000
        # Tax: 250K@5% = 12,500
        assert result.income_tax == 12_500
        # Rebate: min(12,500, 25,000) = 12,500 (income ≤ 700K)
        assert result.rebate_87a == 12_500
        assert result.net_tax == 0  # fully rebated

    def test_taxable_above_rebate_limit(self):
        """₹1M salary → taxable ₹950K > ₹700K → no rebate."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=1000000))
        deductions = _deductions()

        result = compute_tax(income, deductions, taxpayer, "old")

        assert result.taxable_income == 950_000
        # Tax: 300K@0 + 400K@5% + 250K@10% = 0 + 20,000 + 25,000 = 45,000
        assert result.income_tax == 45_000
        assert result.rebate_87a == 0
        assert result.cess == 1_800  # 4% of 45,000
        assert result.net_tax == 46_800

    def test_with_80C_deduction(self):
        """₹10L salary, ₹1.5L 80C → taxable ₹850K."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=1000000))
        deductions = _deductions(section_80c=150000)

        result = compute_tax(income, deductions, taxpayer, "old")

        assert result.gross_total_income == 950_000  # 10L - 50K std ded
        assert result.taxable_income == 800_000  # 950K - 150K 80C
        # Tax: 300K@0 + 400K@5% + 100K@10% = 0 + 20,000 + 10,000 = 30,000
        assert result.income_tax == 30_000
        assert result.cess == 1_200  # 4% of 30,000
        assert result.net_tax == 31_200

    def test_80c_capped_at_150k(self):
        """80C claimed at ₹200K should be capped at ₹150K."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=1000000))
        deductions = _deductions(section_80c=200000)

        result = compute_tax(income, deductions, taxpayer, "old")

        assert result.total_deductions == 150_000
        assert result.taxable_income == 800_000

    def test_surcharge_10_percent(self):
        """₹70L gross salary → taxable ₹69.5L, tax ₹1,775,000, surcharge 10%."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=7000000))
        deductions = _deductions()

        result = compute_tax(income, deductions, taxpayer, "old")

        # GTI = 7M - 50K = 6.95M
        assert result.gross_total_income == 6_950_000
        # Tax: 300K@0 + 400K@5% + 300K@10% + 200K@15% + 300K@20% + 5.45M@30%
        # = 0 + 20K + 30K + 30K + 60K + 1,635K = 1,775,000
        assert result.income_tax == 1_775_000
        # Rebate: taxable > 700K → 0
        assert result.rebate_87a == 0
        # Surcharge: 10% of 1,775,000 = 177,500 (income > 5M but < 1Cr)
        assert result.surcharge == 177_500
        # Cess: 4% of (1,775,000 + 177,500) = 78,100
        assert result.cess == 78_100
        # Net: 1,775,000 + 177,500 + 78,100 = 2,030,600
        assert result.net_tax == 2_030_600

    def test_house_property_loss(self):
        """Self-occupied with ₹150K interest → ₹150K loss."""
        taxpayer = _taxpayer()
        income = _income(
            salary=SalaryIncome(gross_salary=800000),
            house_property=HousePropertyIncome(home_loan_interest=150000, let_out=False),
        )
        deductions = _deductions()

        result = compute_tax(income, deductions, taxpayer, "old")

        # GTI = 750K (salary after std ded) - 150K (HP loss) = 600K
        assert result.gross_total_income == 600_000
        assert result.taxable_income == 600_000
        # Tax: 300K@0 + 300K@5% = 15,000
        assert result.income_tax == 15_000

    def test_house_property_loss_capped_at_200k(self):
        """Self-occupied with ₹300K interest → loss capped at ₹200K."""
        taxpayer = _taxpayer()
        income = _income(
            salary=SalaryIncome(gross_salary=800000),
            house_property=HousePropertyIncome(home_loan_interest=300000, let_out=False),
        )
        deductions = _deductions()

        result = compute_tax(income, deductions, taxpayer, "old")

        # HP loss = -200,000 (capped)
        assert result.gross_total_income == 550_000  # 750K - 200K
        # Tax: 300K@0 + 250K@5% = 12,500
        assert result.income_tax == 12_500

    def test_computation_steps_populated(self):
        """Every computation should have at least 6 steps for explainability."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=1000000))
        deductions = _deductions()

        result = compute_tax(income, deductions, taxpayer, "old")

        assert len(result.steps) >= 6
        assert all(s.result is not None for s in result.steps)


class TestTaxEngineNewRegime:
    """Tests for new regime computation."""

    def test_simple_salaried_no_deductions(self):
        """₹500K salary → GTI ₹425K, taxable ₹425K, tax ₹0."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=500000))
        deductions = _deductions()

        result = compute_tax(income, deductions, taxpayer, "new")

        # GTI = 500K - 75K std ded = 425K
        assert result.gross_total_income == 425_000
        # Tax: 400K@0 + 25K@5% = 1,250
        assert result.income_tax == 1_250
        # Rebate: taxable 425K ≤ 1,200K → full rebate = 1,250
        assert result.rebate_87a == 1_250
        assert result.net_tax == 0

    def test_no_old_regime_deductions(self):
        """80C should be 0 in new regime even if claimed."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=1000000))
        deductions = _deductions(section_80c=150000)

        result_old = compute_tax(income, deductions, taxpayer, "old")
        result_new = compute_tax(income, deductions, taxpayer, "new")

        # Old: 80C reduces taxable
        assert result_old.total_deductions == 150_000
        # New: 80C excluded
        assert result_new.total_deductions == 0

    def test_new_regime_high_detailed_tax(self):
        """₹20L salary → new regime tax calculation."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=2000000))
        deductions = _deductions()

        result = compute_tax(income, deductions, taxpayer, "new")

        # GTI = 2M - 75K = 1,925,000
        assert result.gross_total_income == 1_925_000
        # Tax:
        # 400K@0 = 0
        # 400K@5% = 20,000
        # 400K@10% = 40,000
        # 400K@15% = 60,000
        # 325K@20% = 65,000
        # Total = 185,000
        assert result.income_tax == 185_000
        # No rebate (income > 1.2M)
        assert result.rebate_87a == 0
        assert result.cess == 7_400  # 4% of 185,000
        assert result.net_tax == 192_400

    def test_new_regime_rebate_boundary(self):
        """Exactly ₹12L taxable → full rebate in new regime."""
        taxpayer = _taxpayer()
        # Need GTI to be exactly 12L
        # With 75K std deduction: gross_salary = 12,75,000
        income = _income(salary=SalaryIncome(gross_salary=1275000))
        deductions = _deductions()

        result = compute_tax(income, deductions, taxpayer, "new")

        assert result.taxable_income == 1_200_000
        # Tax: 400K@0 + 400K@5% + 400K@10% = 0 + 20,000 + 40,000 = 60,000
        assert result.income_tax == 60_000
        # Rebate = 60,000 (full, income ≤ 12L)
        assert result.rebate_87a == 60_000
        assert result.net_tax == 0


class TestTaxEngineEdgeCases:
    def test_invalid_regime_raises(self):
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=500000))
        deductions = _deductions()

        with pytest.raises(ValueError, match="Invalid regime"):
            compute_tax(income, deductions, taxpayer, "invalid")  # type: ignore[arg-type]

    def test_zero_income(self):
        taxpayer = _taxpayer()
        income = _income()
        deductions = _deductions()

        result = compute_tax(income, deductions, taxpayer, "old")

        assert result.gross_total_income == 0
        assert result.taxable_income == 0
        assert result.income_tax == 0
        assert result.net_tax == 0

    def test_taxable_clamped_to_zero(self):
        """Large deductions can't make taxable negative."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=500000))
        deductions = _deductions(section_80c=150000)

        result = compute_tax(income, deductions, taxpayer, "old")

        assert result.taxable_income == max(result.gross_total_income - result.total_deductions, 0)
        assert result.taxable_income >= 0
