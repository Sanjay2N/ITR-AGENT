from enum import Enum
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, Field

Rupee = int


class ResidentialStatus(str, Enum):
    RESIDENT = "resident"
    NON_RESIDENT = "non_resident"
    RNOR = "rnor"


class FilingStatus(str, Enum):
    INDIVIDUAL = "individual"
    HUF = "huf"
    INDIVIDUAL_NRI = "individual_nri"
    INDIVIDUAL_AOP = "individual_aop"


class Gender(str, Enum):
    MALE = "male"
    FEMALE = "female"
    OTHER = "other"


class Taxpayer(BaseModel):
    pan: str = Field(pattern=r"^[A-Z]{5}[0-9]{4}[A-Z]$", description="Indian PAN format")
    name: str = Field(min_length=2)
    date_of_birth: str | None = None
    gender: Gender = Gender.OTHER
    residential_status: ResidentialStatus = ResidentialStatus.RESIDENT
    filing_status: FilingStatus = FilingStatus.INDIVIDUAL
    is_senior_citizen: bool = False
    is_super_senior_citizen: bool = False

    def masked_pan(self) -> str:
        return f"{self.pan[:2]}XXXXX{self.pan[-2:]}"


class Deductions(BaseModel):
    """Chapter VI-A and other deductions. All amounts in whole rupees."""

    section_80c: Rupee = 0  # 80C-80CCC-80CCD(1): PF, ELSS, LIC, PPF, etc. cap 1.5L
    section_80d_self_family: Rupee = 0  # health insurance premium
    section_80d_parents: Rupee = 0
    section_80g: Rupee = 0  # donations
    section_80ccd_1b: Rupee = 0  # NPS self, cap 50k
    section_80ccd_2: Rupee = 0  # employer NPS (allowed in new regime)
    section_24b_home_loan_interest: Rupee = 0
    section_80ee: Rupee = 0  # first-home buyer interest
    section_80eea: Rupee = 0  # affordable housing interest
    section_80tta: Rupee = 0  # savings interest, cap 10k
    section_80ttb: Rupee = 0  # senior citizen savings interest, cap 50k
    section_80u: Rupee = 0  # disability

    # Deductions allowed in BOTH regimes (Chapter VI-A section 80CCD(2) employer NPS)
    BOTH_REGIME_DEDUCTIONS: ClassVar[frozenset[str]] = frozenset({"section_80ccd_2"})

    # Deductions allowed ONLY in old regime (Chapter VI-A sections not permitted under §115BAC)
    OLD_REGIME_ONLY_DEDUCTIONS: ClassVar[frozenset[str]] = frozenset(
        {
            "section_80c",
            "section_80d_self_family",
            "section_80d_parents",
            "section_80g",
            "section_80ccd_1b",
            "section_80ee",
            "section_80eea",
            "section_80tta",
            "section_80ttb",
            "section_80u",
        }
    )

    def eligible_deductions(self, regime: Literal["old", "new"]) -> dict[str, Rupee]:
        """Return only deductions eligible under the given regime."""
        if regime == "old":
            return self.model_dump()
        eligible: dict[str, Rupee] = {}
        for field_name, value in self.model_dump().items():
            if field_name in self.BOTH_REGIME_DEDUCTIONS:
                eligible[field_name] = value
        return eligible

    @property
    def total(self) -> Rupee:
        return sum(self.model_dump().values())


class SalaryIncome(BaseModel):
    gross_salary: Rupee = 0
    allowances_taxable: Rupee = 0
    perquisites_taxable: Rupee = 0
    profit_in_lieu: Rupee = 0
    standard_deduction: Rupee = 0
    professional_tax: Rupee = 0
    employer_epf: Rupee = 0


class HousePropertyIncome(BaseModel):
    rent_received: Rupee = 0
    municipal_taxes: Rupee = 0
    home_loan_interest: Rupee = 0
    let_out: bool = True

    @property
    def annual_value(self) -> Rupee:
        return max(self.rent_received - self.municipal_taxes, 0)

    @property
    def taxable(self) -> Rupee:
        if not self.let_out:
            # Self-occupied: interest deduction up to ₹200,000 as loss
            interest_loss = min(self.home_loan_interest, 200_000)
            return -interest_loss
        # Let-out: AV - 30% standard deduction - interest (loss capped at ₹200,000)
        net = self.annual_value - (self.annual_value * 30 // 100) - self.home_loan_interest
        return max(net, -200_000)


class CapitalGainsIncome(BaseModel):
    short_term_gains: Rupee = 0
    long_term_gains: Rupee = 0


class BusinessIncome(BaseModel):
    profit: Rupee = 0
    presumptive_profit_44ad: Rupee = 0


class OtherSourcesIncome(BaseModel):
    savings_interest: Rupee = 0
    fd_interest: Rupee = 0
    other_interest: Rupee = 0
    dividend: Rupee = 0

    @property
    def total(self) -> Rupee:
        return sum(self.model_dump().values())


class IncomeHeads(BaseModel):
    salary: SalaryIncome = Field(default_factory=SalaryIncome)
    house_property: HousePropertyIncome = Field(default_factory=HousePropertyIncome)
    business: BusinessIncome = Field(default_factory=BusinessIncome)
    capital_gains: CapitalGainsIncome = Field(default_factory=CapitalGainsIncome)
    other_sources: OtherSourcesIncome = Field(default_factory=OtherSourcesIncome)

    def gross_salary_income(
        self, regime: Literal["old", "new"], standard_deduction: Rupee | None = None
    ) -> Rupee:
        std_ded = (
            standard_deduction if standard_deduction is not None else self.salary.standard_deduction
        )
        return max(
            self.salary.gross_salary
            + self.salary.allowances_taxable
            + self.salary.perquisites_taxable
            + self.salary.profit_in_lieu
            - std_ded
            - self.salary.professional_tax,
            0,
        )

    def gross_total_income(
        self, regime: Literal["old", "new"], standard_deduction: Rupee | None = None
    ) -> Rupee:
        salary_taxable = self.gross_salary_income(regime, standard_deduction)
        return (
            salary_taxable
            + self.house_property.taxable
            + self.business.profit
            + self.business.presumptive_profit_44ad
            + self.capital_gains.short_term_gains
            + self.capital_gains.long_term_gains
            + self.other_sources.total
        )


class ComputationStep(BaseModel):
    """A single deterministic, explainable computation."""

    label: str
    inputs: dict[str, Any]
    formula: str
    result: Rupee


class TaxComputation(BaseModel):
    regime: Literal["old", "new"]
    gross_total_income: Rupee
    total_deductions: Rupee
    taxable_income: Rupee
    income_tax: Rupee
    rebate_87a: Rupee
    surcharge: Rupee
    cess: Rupee
    net_tax: Rupee
    steps: list[ComputationStep] = Field(default_factory=list)


class ITRForm(str, Enum):
    ITR_1 = "ITR-1"
    ITR_2 = "ITR-2"
    ITR_3 = "ITR-3"
    ITR_4 = "ITR-4"
    ITR_5 = "ITR-5"
    ITR_6 = "ITR-6"
    ITR_7 = "ITR-7"
    NOT_APPLICABLE = "NOT-APPLICABLE"


class Reason(BaseModel):
    """Attached to decisions for explainability."""

    rule_ref: str
    explanation: str
    severity: Literal["info", "warning", "error"] = "info"


class ITRFormChoice(BaseModel):
    form: ITRForm
    reason: Reason
    alternatives: list[tuple[ITRForm, str]] = Field(default_factory=list)


class RegimeComparison(BaseModel):
    old: TaxComputation
    new: TaxComputation
    recommended: Literal["old", "new"]
    savings: Rupee  # new.net_tax - old.net_tax (negative = old is cheaper)
    reasons: list[Reason] = Field(default_factory=list)


class ValidationCheck(BaseModel):
    field: str
    passed: bool
    message: str
    severity: Literal["info", "warning", "error"] = "error"
    fix_suggestion: str | None = None


class MissingDocument(BaseModel):
    document_type: str
    description: str
    required_for: str
    reason: str


class ValidationReport(BaseModel):
    passed: bool
    checks: list[ValidationCheck] = Field(default_factory=list)
    missing_documents: list[MissingDocument] = Field(default_factory=list)
    warnings: list[ValidationCheck] = Field(default_factory=list)
    errors: list[ValidationCheck] = Field(default_factory=list)


class EligibilityCheck(BaseModel):
    eligible: bool
    reasons: list[Reason]
    allowed_filing_statuses: list[str]


class FilingSummary(BaseModel):
    """Complete filing-ready summary with explanations."""

    taxpayer_name: str = ""
    masked_pan: str = ""
    assessment_year: str = ""

    # Income breakdown
    income_head_totals: dict[str, Rupee] = Field(default_factory=dict)
    gross_total_income: Rupee = 0

    # Deduction breakdown
    deduction_breakdown: dict[str, Rupee] = Field(default_factory=dict)
    total_deductions: Rupee = 0
    taxable_income: Rupee = 0

    # Regime comparison
    old_regime_tax: Rupee = 0
    new_regime_tax: Rupee = 0
    recommended_regime: str = ""
    regime_savings: Rupee = 0
    regime_reasons: list[str] = Field(default_factory=list)

    # Form
    recommended_form: str = ""
    form_reason: str = ""

    # Tax computation (old regime)
    income_tax: Rupee = 0
    rebate_87a: Rupee = 0
    surcharge: Rupee = 0
    cess: Rupee = 0
    net_tax: Rupee = 0
    computation_steps: list[ComputationStep] = Field(default_factory=list)

    # Missing documents
    missing_documents: list[str] = Field(default_factory=list)

    # Next steps
    next_steps: list[str] = Field(default_factory=list)

    # Disclaimer
    disclaimer: str = (
        "This is an AI-assisted summary for educational purposes only. "
        "Verify all values against official tax rules and documents before filing. "
        "The agent never files returns on your behalf."
    )
