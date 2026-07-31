"""Tests for completeness and consistency validation."""

from __future__ import annotations

from app.domain.models import (
    Deductions,
    IncomeHeads,
    SalaryIncome,
    Taxpayer,
)
from app.domain.validation import validate


def _taxpayer(**kwargs) -> Taxpayer:
    defaults = dict(pan="ABCDE1234F", name="Test User", date_of_birth="1990-01-01")
    defaults.update(kwargs)
    return Taxpayer(**defaults)


def _income(**kwargs) -> IncomeHeads:
    return IncomeHeads(**kwargs)


def _deductions(**kwargs) -> Deductions:
    return Deductions(**kwargs)


class TestValidation:
    def test_valid_profile_passes(self):
        """Complete profile with salary income → passes."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=800000))
        deductions = _deductions()

        report = validate(taxpayer, income, deductions)
        assert report.passed is True
        assert len(report.errors) == 0

    def test_missing_taxpayer_fails(self):
        """No taxpayer profile → fails."""
        income = _income(salary=SalaryIncome(gross_salary=800000))
        deductions = _deductions()

        report = validate(None, income, deductions)
        assert report.passed is False
        assert any("Taxpayer profile is missing" in c.message for c in report.checks)

    def test_missing_income_fails(self):
        """No income data → fails with missing document."""
        taxpayer = _taxpayer()

        report = validate(taxpayer, None, None)
        assert report.passed is False
        assert any("Income data is missing" in c.message for c in report.checks)
        assert len(report.missing_documents) > 0

    def test_missing_dob_is_warning(self):
        """Missing DOB → warning, not error."""
        taxpayer = _taxpayer(date_of_birth=None)
        income = _income(salary=SalaryIncome(gross_salary=800000))

        report = validate(taxpayer, income, _deductions())
        assert report.passed is True  # warnings don't fail validation
        assert any("Date of birth" in c.message for c in report.warnings)

    def test_80c_80d_document_requirements(self):
        """Claiming 80C/80D without docs → missing documents flagged."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=800000))
        deductions = _deductions(section_80c=150000, section_80d_self_family=25000)

        report = validate(taxpayer, income, deductions)
        doc_types = [d.document_type for d in report.missing_documents]
        assert "80C Proof" in doc_types
        assert "80D Proof" in doc_types

    def test_high_80c_flagged(self):
        """80C above cap → warning."""
        taxpayer = _taxpayer()
        income = _income(salary=SalaryIncome(gross_salary=800000))
        deductions = _deductions(section_80c=200000)

        report = validate(taxpayer, income, deductions)
        assert any("exceeds cap" in w.message for w in report.warnings)

    def test_non_resident_warning(self):
        """Non-resident status → warning."""
        taxpayer = _taxpayer(residential_status="non_resident")
        income = _income(salary=SalaryIncome(gross_salary=800000))

        report = validate(taxpayer, income, _deductions())
        assert any("Non-resident" in w.message for w in report.warnings)

    def test_no_income_warning(self):
        """Zero income → warning."""
        taxpayer = _taxpayer()
        income = _income()

        report = validate(taxpayer, income, _deductions())
        assert any("No income detected" in w.message for w in report.warnings)
