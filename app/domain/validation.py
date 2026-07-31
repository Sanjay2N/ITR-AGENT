"""Completeness and consistency validation rules for ITR filing.

These rules check whether all required fields and documents are present,
and whether the data is internally consistent.
"""

from __future__ import annotations

from app.domain.models import (
    Deductions,
    IncomeHeads,
    MissingDocument,
    Taxpayer,
    ValidationCheck,
    ValidationReport,
)


def _check(
    field: str, condition: bool, message: str, severity: str = "error", fix: str | None = None
) -> ValidationCheck:
    return ValidationCheck(
        field=field,
        passed=condition,
        message=message,
        severity=severity,  # type: ignore[arg-type]
        fix_suggestion=fix,
    )


def validate(
    taxpayer: Taxpayer | None,
    income: IncomeHeads | None,
    deductions: Deductions | None,
) -> ValidationReport:
    """Run all validation checks on the taxpayer's data.

    Returns a ValidationReport with passes, failures, and missing documents.
    """
    checks: list[ValidationCheck] = []
    missing_docs: list[MissingDocument] = []
    errors: list[ValidationCheck] = []
    warnings: list[ValidationCheck] = []

    # --- Basic taxpayer checks ---
    if taxpayer is None:
        checks.append(
            _check(
                "taxpayer",
                False,
                "Taxpayer profile is missing.",
                "error",
                "Complete the eligibility/profile step.",
            )
        )
        return ValidationReport(
            passed=False,
            checks=checks,
            missing_documents=missing_docs,
            warnings=warnings,
            errors=errors + [checks[-1]],
        )

    checks.append(
        _check(
            "taxpayer.pan",
            True,
            f"PAN: {taxpayer.masked_pan()} ✓",
        )
    )

    if not taxpayer.name or len(taxpayer.name) < 2:
        checks.append(
            _check(
                "taxpayer.name",
                False,
                "Name is missing or too short.",
                "error",
            )
        )
        errors.append(checks[-1])
    else:
        checks.append(_check("taxpayer.name", True, "Name ✓"))

    if taxpayer.date_of_birth is None:
        checks.append(
            _check(
                "taxpayer.date_of_birth",
                False,
                "Date of birth is missing.",
                "warning",
                "Required for age-based exemptions and senior citizen rules.",
            )
        )
        warnings.append(checks[-1])
    else:
        checks.append(_check("taxpayer.date_of_birth", True, "DOB ✓"))

    if taxpayer.residential_status == "non_resident":
        warnings.append(
            _check(
                "tax_payer.residential_status",
                True,
                "Non-resident status: some deductions and exemptions may not apply.",
                "warning",
            )
        )
        checks.append(checks[-1])

    # --- Income checks ---
    if income is None:
        checks.append(
            _check(
                "income",
                False,
                "Income data is missing.",
                "error",
                "Complete document extraction and classification.",
            )
        )
        errors.append(checks[-1])
        missing_docs.append(
            MissingDocument(
                document_type="Form 16",
                description="Salary Income Certificate / Form 16",
                required_for="Salary income head",
                reason="No salary income data extracted.",
            )
        )
        return ValidationReport(
            passed=False,
            checks=checks,
            missing_documents=missing_docs,
            warnings=warnings,
            errors=errors,
        )

    total_income = income.gross_total_income("old")
    if total_income == 0:
        checks.append(
            _check(
                "income",
                False,
                "No income detected across all heads.",
                "warning",
                "Verify that documents were extracted correctly.",
            )
        )
        warnings.append(checks[-1])
    else:
        checks.append(
            _check(
                "income",
                True,
                f"Total income: ₹{total_income:,} ✓",
            )
        )

    # --- House property cross-check ---
    if income.house_property.home_loan_interest > 0 and not income.house_property.let_out:
        interest = income.house_property.home_loan_interest
        cap = 200_000
        if interest > cap:
            checks.append(
                _check(
                    "income.house_property.interest",
                    True,
                    f"Home loan interest ₹{interest:,} exceeds self-occupied cap "
                    f"of ₹{cap:,}. Only ₹{cap:,} will be used for computation.",
                    "warning",
                )
            )
            warnings.append(checks[-1])

    # --- Deduction consistency ---
    if deductions is not None:
        total_ded = sum(v for v in deductions.model_dump().values() if isinstance(v, (int, float)))
        if total_ded > 0:
            checks.append(
                _check(
                    "deductions",
                    True,
                    f"Total deductions claimed: ₹{total_ded:,} ✓",
                )
            )

            if deductions.section_80c > 150_000:
                checks.append(
                    _check(
                        "deductions.section_80c",
                        False,
                        f"§80C claimed ₹{deductions.section_80c:,} exceeds cap of ₹1,50,000. "
                        f"Only ₹1,50,000 will be used.",
                        "warning",
                    )
                )
                warnings.append(checks[-1])

            if deductions.section_80d_self_family + deductions.section_80d_parents > 175_000:
                checks.append(
                    _check(
                        "deductions.section_80d",
                        True,
                        "Total §80D exceeds typical caps. Verify age-based limits.",
                        "warning",
                    )
                )
                warnings.append(checks[-1])

            # Document requirement checks
            if deductions.section_80c > 0:
                missing_docs.append(
                    MissingDocument(
                        document_type="80C Proof",
                        description="PF statement, ELSS redemption, PPF passbook, LIC premium receipt",
                        required_for="§80C deduction",
                        reason="Claiming §80C deduction but no supporting document uploaded.",
                    )
                )
            if deductions.section_80d_self_family > 0 or deductions.section_80d_parents > 0:
                missing_docs.append(
                    MissingDocument(
                        document_type="80D Proof",
                        description="Medical insurance premium receipt",
                        required_for="§80D deduction",
                        reason="Claiming §80D deduction but no supporting document uploaded.",
                    )
                )

    # --- Cross-head checks ---
    if income.house_property.let_out and income.house_property.rent_received == 0:
        if income.house_property.home_loan_interest > 0:
            warnings.append(
                _check(
                    "income.house_property.let_out",
                    True,
                    "Property marked as let-out but no rent received. "
                    "Consider marking as self-occupied for simpler tax treatment.",
                    "warning",
                )
            )

    # --- Final result ---
    all_passed = len(errors) == 0
    return ValidationReport(
        passed=all_passed,
        checks=checks,
        missing_documents=missing_docs,
        warnings=warnings,
        errors=errors,
    )
