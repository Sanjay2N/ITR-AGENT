"""Pydantic schemas for structured document extraction.

Each document type (Form 16, rent receipt, bank statement, etc.) has its own
schema. These schemas define the exact structure of extracted data and include
field descriptions to guide LLM extraction.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.domain.models import Rupee


class ExtractionMetadata(BaseModel):
    """Metadata about how a field was extracted."""

    confidence: float = 0.0
    source_pages: list[int] = Field(default_factory=list)
    raw_text_snippet: str | None = None


class Form16(BaseModel):
    """Structured extraction from Form 16 / Form 16A (salary)."""

    # Part A: Employee details
    employer_name: str = Field(default="", description="Name of the employer/organization")
    employer_pan: str | None = Field(default=None, description="Employer PAN (if available)")
    employee_name: str = Field(default="", description="Full name of the employee")
    employee_pan: str = Field(pattern=r"^[A-Z]{5}[0-9]{4}[A-Z]$", description="Employee PAN")
    assessment_year: str = Field(default="2026-27", description="Assessment year (e.g., 2026-27)")
    utr_number: str | None = Field(default=None, description="UTR number for Tax Deposit")

    # Part B: Salary details
    gross_salary: Rupee = Field(default=0, description="Gross salary as per Form 16")
    section_16_deduction: Rupee = Field(
        default=50000, description="Standard deduction under Section 16"
    )
    net_salary: Rupee = Field(default=0, description="Net salary after deductions")
    allowances_taxable: Rupee = Field(default=0, description="Taxable allowances")
    perquisites_taxable: Rupee = Field(default=0, description="Perquisites taxable value")
    profit_in_lieu: Rupee = Field(default=0, description="Profit in lieu of salary")
    professional_tax: Rupee = Field(default=0, description="Professional tax paid")

    # Part C: Tax details
    tax_deducted_at_source: Rupee = Field(default=0, description="Total TDS deducted")
    tax_payable: Rupee = Field(default=0, description="Tax payable as per Form 16")
    tax_relief: Rupee = Field(default=0, description="Tax relief claimed")
    balance_tax_payable: Rupee = Field(default=0, description="Balance tax payable/refundable")

    # Part D: Other income
    other_income: Rupee = Field(default=0, description="Income from other sources as per Form 16")

    # Provenance
    extraction_confidence: float = Field(default=0.0, description="Confidence score 0-1")
    extraction_sources: list[str] = Field(
        default_factory=list, description="Source pages or sections"
    )


class RentReceipt(BaseModel):
    """Structured extraction from rent receipts / rent agreements."""

    landlord_name: str = Field(default="Not found", description="Name of the landlord")
    landlord_pan: str | None = Field(default=None, description="Landlord PAN")
    tenant_name: str = Field(default="", description="Name of the tenant")
    tenant_pan: str | None = Field(default=None, description="Tenant PAN")
    property_address: str = Field(default="", description="Full property address")
    monthly_rent: Rupee = Field(default=0, description="Monthly rent amount")
    period_from: str = Field(default="2026-04-01", description="Rent period start date")
    period_to: str = Field(default="2027-03-31", description="Rent period end date")
    municipal_taxes_paid: Rupee = Field(default=0, description="Municipal taxes paid by tenant")
    is_let_out: bool = Field(default=True, description="Whether property is let out")
    deposit_amount: Rupee = Field(default=0, description="Security deposit amount")
    extraction_confidence: float = Field(default=0.0)
    extraction_sources: list[str] = Field(default_factory=list)


class BankStatementSummary(BaseModel):
    """Structured extraction from bank statements — interest and dividend lines."""

    account_number_masked: str = Field(default="XXXXXX1234", description="Masked account number")
    bank_name: str = Field(default="Not found", description="Name of the bank")
    account_holder_name: str = Field(default="", description="Account holder name")
    interest_earned: Rupee = Field(default=0, description="Total interest earned (savings + FD)")
    savings_interest: Rupee = Field(default=0, description="Interest from savings account")
    fd_interest: Rupee = Field(default=0, description="Fixed deposit interest")
    dividend_income: Rupee = Field(default=0, description="Dividend income received")
    period_from: str = Field(default="2026-04-01", description="Statement period start")
    period_to: str = Field(default="2027-03-31", description="Statement period end")
    extraction_confidence: float = Field(default=0.0)
    extraction_sources: list[str] = Field(default_factory=list)


class InterestCertificate(BaseModel):
    """Structured extraction from interest certificates (bank FD interest)."""

    bank_name: str = Field(default="Not found", description="Bank name")
    account_number_masked: str = Field(default="XXXXXX1234", description="Masked account")
    interest_amount: Rupee = Field(default=0, description="Total interest amount")
    interest_type: Literal["savings", "fd", "fixed_deposit", "recurring"] = Field(
        default="fd", description="Type of interest"
    )
    period_from: str = Field(default="2026-04-01", description="Interest period start")
    period_to: str = Field(default="2027-03-31", description="Interest period end")
    tds_deducted: Rupee = Field(default=0, description="TDS deducted on interest")
    extraction_confidence: float = Field(default=0.0)
    extraction_sources: list[str] = Field(default_factory=list)


class CapitalGainsNote(BaseModel):
    """Structured extraction from capital gains statements / sale deeds."""

    asset_type: Literal["equity", "mutual_fund", "property", "bond", "other"] = Field(
        default="equity", description="Type of asset sold"
    )
    short_term_gains: Rupee = Field(default=0, description="Short-term capital gains (STCG)")
    long_term_gains: Rupee = Field(default=0, description="Long-term capital gains (LTCG)")
    sale_date: str | None = Field(default=None, description="Date of sale")
    purchase_date: str | None = Field(default=None, description="Date of purchase")
    sale_value: Rupee = Field(default=0, description="Sale value")
    purchase_value: Rupee = Field(default=0, description="Purchase value / cost of acquisition")
    expenses_incurred: Rupee = Field(
        default=0, description="Expenses incurred wholly in connection with transfer"
    )
    indexation_applied: bool = Field(
        default=False, description="Whether indexation benefit was applied"
    )
    is_equity: bool = Field(default=True, description="Whether the asset is equity")
    extraction_confidence: float = Field(default=0.0)
    extraction_sources: list[str] = Field(default_factory=list)


class Form26Q(BaseModel):
    """Structured extraction from Form 26Q (TDS on non-salary payments)."""

    tds_amount: Rupee = Field(default=0, description="Total TDS deducted")
    tds_section: str = Field(default="", description="Section under which TDS was deducted")
    tds_certificate_number: str | None = Field(default=None, description="TDS certificate number")
    tds_period_from: str = Field(default="2026-04-01", description="TDS period from")
    tds_period_to: str = Field(default="2027-03-31", description="TDS period to")
    deductor_name: str = Field(default="Not found", description="Name of the deductor")
    deductor_pan: str | None = Field(default=None, description="Deductor PAN")
    extraction_confidence: float = Field(default=0.0)
    extraction_sources: list[str] = Field(default_factory=list)


# Schema registry: maps document type string → Pydantic schema class
SCHEMA_REGISTRY: dict[str, type[BaseModel]] = {
    "form16": Form16,
    "rent_receipt": RentReceipt,
    "bank_statement": BankStatementSummary,
    "interest_certificate": InterestCertificate,
    "capital_gains": CapitalGainsNote,
    "form26q": Form26Q,
}


def get_schema_for_document_type(doc_type: str) -> type[BaseModel] | None:
    """Return the Pydantic schema for a given document type string."""
    return SCHEMA_REGISTRY.get(doc_type)
