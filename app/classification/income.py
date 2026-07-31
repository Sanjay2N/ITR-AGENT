"""Income classification: maps extracted records to the five heads of income.

The five heads of income as per Indian Income Tax Act:
1. Salary (Head I)
2. House Property (Head II)
3. Business/Profession (Head III)
4. Capital Gains (Head IV)
5. Other Sources (Head V)
"""

from __future__ import annotations

from pydantic import BaseModel

from app.domain.models import (
    BusinessIncome,
    CapitalGainsIncome,
    Deductions,
    IncomeHeads,
    OtherSourcesIncome,
    SalaryIncome,
    HousePropertyIncome,
)
from app.extraction.extractor import ExtractedRecord


class ClassificationResult(BaseModel):
    """Result of classifying extracted records into income heads and deductions."""

    income_heads: IncomeHeads
    deductions: Deductions
    sources: list[dict]  # provenance links: record_id → field → income_head

    model_config = {"arbitrary_types_allowed": True}


class IncomeClassifier:
    """Classifies extracted records into the five income heads."""

    def classify(self, records: list[ExtractedRecord]) -> IncomeHeads:
        """Map extracted records to IncomeHeads."""
        salary = SalaryIncome()
        house_property = HousePropertyIncome(let_out=False)
        business = BusinessIncome()
        capital_gains = CapitalGainsIncome()
        other_sources = OtherSourcesIncome()

        for record in records:
            schema_type = record.schema_type
            data = record.data

            if schema_type == "Form16":
                self._classify_form16(data, salary, other_sources)
            elif schema_type == "RentReceipt":
                self._classify_rent_receipt(data, house_property)
            elif schema_type == "BankStatementSummary":
                self._classify_bank_statement(data, other_sources)
            elif schema_type == "InterestCertificate":
                self._classify_interest_certificate(data, other_sources)
            elif schema_type == "CapitalGainsNote":
                self._classify_capital_gains(data, capital_gains)

        return IncomeHeads(
            salary=salary,
            house_property=house_property,
            business=business,
            capital_gains=capital_gains,
            other_sources=other_sources,
        )

    def _classify_form16(self, data: dict, salary: SalaryIncome, other: OtherSourcesIncome) -> None:
        """Extract salary income from Form 16 data."""
        salary.gross_salary = data.get("gross_salary", 0)
        salary.allowances_taxable = data.get("allowances_taxable", 0)
        salary.perquisites_taxable = data.get("perquisites_taxable", 0)
        salary.profit_in_lieu = data.get("profit_in_lieu", 0)
        salary.standard_deduction = data.get("section_16_deduction", 50000)
        salary.professional_tax = data.get("professional_tax", 0)
        salary.employer_epf = data.get("employer_epf", 0)

        # TDS goes to deductions (80TTA/80TTB if senior, otherwise just tracked)
        if data.get("tax_deducted_at_source", 0) > 0:
            other.savings_interest = data.get("tax_deducted_at_source", 0)

    def _classify_rent_receipt(self, data: dict, hp: HousePropertyIncome) -> None:
        """Extract house property income from rent receipt."""
        if data.get("is_let_out", True):
            hp.let_out = True
            hp.rent_received = data.get("monthly_rent", 0) * 12
            hp.municipal_taxes = data.get("municipal_taxes_paid", 0)
        else:
            hp.let_out = False

        hp.home_loan_interest = data.get("home_loan_interest", 0)

    def _classify_bank_statement(self, data: dict, other: OtherSourcesIncome) -> None:
        """Extract other sources income from bank statement."""
        other.savings_interest += data.get("savings_interest", 0)
        other.fd_interest += data.get("fd_interest", 0)
        other.dividend += data.get("dividend_income", 0)

    def _classify_interest_certificate(self, data: dict, other: OtherSourcesIncome) -> None:
        """Extract other sources income from interest certificate."""
        interest_type = data.get("interest_type", "fd")
        amount = data.get("interest_amount", 0)
        if interest_type == "savings":
            other.savings_interest += amount
        else:
            other.fd_interest += amount

    def _classify_capital_gains(self, data: dict, cg: CapitalGainsIncome) -> None:
        """Extract capital gains from capital gains note."""
        cg.short_term_gains = data.get("short_term_gains", 0)
        cg.long_term_gains = data.get("long_term_gains", 0)


class DeductionClassifier:
    """Classifies extracted records into tax deduction sections."""

    def classify(self, records: list[ExtractedRecord]) -> Deductions:
        """Map extracted records to Deductions by section."""
        deductions = Deductions()

        for record in records:
            schema_type = record.schema_type
            data = record.data

            if schema_type == "Form16":
                self._classify_form16_deductions(data, deductions)
            elif schema_type == "RentReceipt":
                self._classify_rent_receipt_deductions(data, deductions)

        return deductions

    def _classify_form16_deductions(self, data: dict, deductions: Deductions) -> None:
        """Extract deduction sections from Form 16."""
        # Employer EPF contribution → 80C
        deductions.section_80ccd_2 = data.get("employer_epf", 0)

    def _classify_rent_receipt_deductions(self, data: dict, deductions: Deductions) -> None:
        """Extract deduction sections from rent receipt."""
        if data.get("home_loan_interest", 0) > 0:
            deductions.section_24b_home_loan_interest = data.get("home_loan_interest", 0)


class ClassificationService:
    """Orchestrates income and deduction classification."""

    def __init__(self) -> None:
        self._income_classifier = IncomeClassifier()
        self._deduction_classifier = DeductionClassifier()

    def classify_all(self, records: list[ExtractedRecord]) -> tuple[IncomeHeads, Deductions]:
        """Classify all extracted records into income heads and deductions."""
        income = self._income_classifier.classify(records)
        deductions = self._deduction_classifier.classify(records)
        return income, deductions
