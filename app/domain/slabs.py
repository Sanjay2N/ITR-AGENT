from dataclasses import dataclass

from pydantic import BaseModel, Field


class Slab(BaseModel):
    lower: int = Field(ge=0, description="Lower bound, inclusive")
    upper: int | None = Field(default=None, description="Upper bound, exclusive; None = infinite")
    rate_percent: float = Field(ge=0, le=100)


class RegimeDefinition(BaseModel):
    regime: str
    slabs: list[Slab]
    standard_deduction: int = 0
    rebate_87a_limit: int = 0
    rebate_87a_cap: int = 0
    surcharge_rates: dict[int, float] = Field(
        default_factory=dict
    )  # taxable income threshold -> rate %
    max_surcharge_rate: float = 0
    cess_percent: float = 4.0
    notes: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class _RegimeTable:
    assessment_year: str
    old: RegimeDefinition
    new: RegimeDefinition


_OLD_SLABS_AY_2026_27 = [
    Slab(lower=0, upper=300_000, rate_percent=0.0),
    Slab(lower=300_000, upper=700_000, rate_percent=5.0),
    Slab(lower=700_000, upper=1_000_000, rate_percent=10.0),
    Slab(lower=1_000_000, upper=1_200_000, rate_percent=15.0),
    Slab(lower=1_200_000, upper=1_500_000, rate_percent=20.0),
    Slab(lower=1_500_000, upper=None, rate_percent=30.0),
]

_NEW_SLABS_AY_2026_27 = [
    Slab(lower=0, upper=400_000, rate_percent=0.0),
    Slab(lower=400_000, upper=800_000, rate_percent=5.0),
    Slab(lower=800_000, upper=1_200_000, rate_percent=10.0),
    Slab(lower=1_200_000, upper=1_600_000, rate_percent=15.0),
    Slab(lower=1_600_000, upper=2_000_000, rate_percent=20.0),
    Slab(lower=2_000_000, upper=2_400_000, rate_percent=25.0),
    Slab(lower=2_400_000, upper=None, rate_percent=30.0),
]

# Source: Finance Act 2025 / CBDT for FY 2025-26 (AY 2026-27).
# Educational use only; verify against official tables before real filings.
_REGIME_TABLE = _RegimeTable(
    assessment_year="2026-27",
    old=RegimeDefinition(
        regime="old",
        slabs=_OLD_SLABS_AY_2026_27,
        standard_deduction=50_000,
        rebate_87a_limit=700_000,
        rebate_87a_cap=25_000,
        surcharge_rates={5_000_000: 10.0, 1_00_00_000: 15.0, 2_00_00_000: 25.0, 5_00_00_000: 37.0},
        max_surcharge_rate=37.0,
        notes=[
            "Old regime allows full Chapter VI-A deductions (80C, 80D, 80G, 24(b), HRA exemption).",
            "Basic exemption limit: ₹3,00,000. Senior citizens ₹3,00,000; super seniors ₹5,00,000.",
        ],
    ),
    new=RegimeDefinition(
        regime="new",
        slabs=_NEW_SLABS_AY_2026_27,
        standard_deduction=75_000,
        rebate_87a_limit=1_200_000,
        rebate_87a_cap=0,  # income up to 12L -> tax fully rebated
        surcharge_rates={5_000_000: 10.0, 1_00_00_000: 15.0, 2_00_00_000: 25.0},
        max_surcharge_rate=25.0,
        notes=[
            "New regime (§115BAC) allows only 80CCD(2) employer NPS, 80JJAA, 80LA deductions.",
            "Standard deduction ₹75,000 for salaried individuals.",
        ],
    ),
)


def get_regime(assessment_year: str, regime: str) -> RegimeDefinition:
    if assessment_year != _REGIME_TABLE.assessment_year:
        raise ValueError(f"Unsupported assessment year: {assessment_year}")
    if regime not in ("old", "new"):
        raise ValueError(f"Unsupported regime: {regime}")
    return _REGIME_TABLE.old if regime == "old" else _REGIME_TABLE.new


def tax_on_slabbed_amount(amount: int, slabs: list[Slab]) -> tuple[int, list[tuple[Slab, int]]]:
    """Compute slab-wise tax for a given taxable income amount.

    Returns (total_tax, [(slab, tax_in_this_slab)]).
    """
    remaining = max(amount, 0)
    total = 0
    breakdown: list[tuple[Slab, int]] = []
    for slab in slabs:
        if remaining <= 0:
            break
        if slab.upper is not None:
            slab_width = slab.upper - slab.lower
        else:
            slab_width = remaining  # infinite upper bound: take all remaining
        taxable_in_slab = min(remaining, slab_width)
        if taxable_in_slab <= 0:
            continue
        tax = int(taxable_in_slab * slab.rate_percent / 100)
        total += tax
        remaining -= taxable_in_slab
        breakdown.append((slab, tax))
    return total, breakdown
