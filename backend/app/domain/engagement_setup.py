from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Literal


class DomainValidationError(ValueError):
    """Raised when engagement setup data violates PRD business rules."""


class ComparativeSource(StrEnum):
    TALLY_XML = "TALLY_XML"
    EXCEL_IMPORT = "EXCEL_IMPORT"
    STATEMENT_IMPORT = "STATEMENT_IMPORT"
    PRIOR_ENGAGEMENT = "PRIOR_ENGAGEMENT"
    MANUAL_ENTRY = "MANUAL_ENTRY"
    ZERO_FIRST_YEAR = "ZERO_FIRST_YEAR"
    NONE = "NONE"


class RoundingBasis(StrEnum):
    FULL_RUPEES = "FULL_RUPEES"
    HUNDREDS = "HUNDREDS"
    THOUSANDS = "THOUSANDS"
    LAKHS = "LAKHS"
    MILLIONS = "MILLIONS"
    CRORES = "CRORES"


Constitution = Literal[
    "PROPRIETORSHIP",
    "PARTNERSHIP_REGISTERED",
    "PARTNERSHIP_UNREGISTERED",
    "LLP",
    "LIMITED_LIABILITY_PARTNERSHIP",
    "HUF",
    "AOP",
    "BOI",
    "RESIDENT_WELFARE_ASSOC",
    "SOCIETY_REGISTERED",
    "TRUST_REGISTERED",
    "TRUST_UNREGISTERED",
    "STATUTORY_CORP",
    "OTHER",
]


SPECIAL_FORMAT_SENSITIVE_CONSTITUTIONS = {
    "SOCIETY_REGISTERED",
    "TRUST_REGISTERED",
    "TRUST_UNREGISTERED",
    "STATUTORY_CORP",
    "OTHER",
}


def requires_special_format_confirmation(constitution: str) -> bool:
    return constitution in SPECIAL_FORMAT_SENSITIVE_CONSTITUTIONS


@dataclass(frozen=True)
class ReportingPeriod:
    start: date
    end: date
    is_first_year: bool = False
    is_short_period: bool = False


@dataclass(frozen=True)
class EntityTerminology:
    owners_funds_label: str
    partners_capital_label: str | None
    partners_remuneration_applicable: bool


_ONE_HUNDRED_CRORE = 100_00_00_000


def financial_year_period(financial_year: str) -> ReportingPeriod:
    """Return the Indian April-March reporting period for labels like 2025-26."""
    parts = financial_year.split("-")
    if len(parts) != 2 or len(parts[0]) != 4 or len(parts[1]) != 2:
        raise DomainValidationError("Financial year must use the format YYYY-YY.")

    start_year = int(parts[0])
    expected_suffix = (start_year + 1) % 100
    if int(parts[1]) != expected_suffix:
        raise DomainValidationError("Financial year suffix must match the next year.")

    return validate_reporting_period(date(start_year, 4, 1), date(start_year + 1, 3, 31))


def validate_reporting_period(
    start: date,
    end: date,
    *,
    is_first_year: bool = False,
) -> ReportingPeriod:
    if end < start:
        raise DomainValidationError("Reporting period end date cannot be before start date.")

    full_period_end = _day_before_next_year(start)
    return ReportingPeriod(
        start=start,
        end=end,
        is_first_year=is_first_year,
        is_short_period=end < full_period_end,
    )


def validate_comparative_source(
    *, is_first_year: bool, source: ComparativeSource
) -> ComparativeSource:
    if is_first_year:
        if source != ComparativeSource.ZERO_FIRST_YEAR:
            raise DomainValidationError(
                "An entity in its first year of existence must use zero comparatives."
            )
        return source

    if source in {ComparativeSource.ZERO_FIRST_YEAR, ComparativeSource.NONE}:
        raise DomainValidationError(
            "Zero or missing comparatives are valid only for a first year entity; established "
            "entities require comparative figures from import, prior engagement, or manual entry."
        )
    return source


def validate_rounding_basis(total_income: float, basis: RoundingBasis) -> RoundingBasis:
    if basis == RoundingBasis.FULL_RUPEES:
        return basis

    if total_income < _ONE_HUNDRED_CRORE:
        permitted = {RoundingBasis.HUNDREDS, RoundingBasis.THOUSANDS, RoundingBasis.MILLIONS}
    else:
        permitted = {RoundingBasis.LAKHS, RoundingBasis.MILLIONS, RoundingBasis.CRORES}

    if basis not in permitted:
        raise DomainValidationError(
            f"Rounding basis {basis.value} is not permitted for total income {total_income}."
        )
    return basis


_ROUNDING_SCALES: dict[RoundingBasis, Decimal] = {
    RoundingBasis.FULL_RUPEES: Decimal("1"),
    RoundingBasis.HUNDREDS: Decimal("100"),
    RoundingBasis.THOUSANDS: Decimal("1000"),
    RoundingBasis.LAKHS: Decimal("100000"),
    RoundingBasis.MILLIONS: Decimal("1000000"),
    RoundingBasis.CRORES: Decimal("10000000"),
}


def apply_rounding(amount: Decimal, basis: RoundingBasis | str) -> Decimal:
    """Scale ``amount`` into the presentation unit implied by ``basis``.

    FULL_RUPEES is the identity so internally exact figures (kept at 2 decimal
    places) pass through untouched. Other bases divide by the unit scale and
    re-quantize to 2 decimal places, half-up.
    """
    resolved = basis if isinstance(basis, RoundingBasis) else RoundingBasis(basis)
    scale = _ROUNDING_SCALES[resolved]
    if scale == Decimal("1"):
        return amount
    return (amount / scale).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def terminology_for_constitution(constitution: Constitution) -> EntityTerminology:
    if constitution == "PROPRIETORSHIP":
        return EntityTerminology("Proprietor's Funds", "Proprietor's Capital", False)
    if constitution in {
        "PARTNERSHIP_REGISTERED",
        "PARTNERSHIP_UNREGISTERED",
        "LLP",
        "LIMITED_LIABILITY_PARTNERSHIP",
    }:
        return EntityTerminology("Partners' Funds", "Partners' Capital", True)
    if constitution == "HUF":
        return EntityTerminology("HUF Funds", "HUF Capital", False)
    if constitution in {"AOP", "BOI", "RESIDENT_WELFARE_ASSOC"}:
        return EntityTerminology("Members' Funds", "Members' Capital", False)
    if constitution in {"TRUST_REGISTERED", "TRUST_UNREGISTERED"}:
        return EntityTerminology("Trust Corpus / Trustee Funds", None, False)
    if constitution == "SOCIETY_REGISTERED":
        return EntityTerminology("Society Funds", None, False)
    return EntityTerminology("Owners' Funds", "Capital", False)


def _day_before_next_year(start: date) -> date:
    try:
        anniversary = start.replace(year=start.year + 1)
    except ValueError:
        anniversary = date(start.year + 1, 3, 1)
    return anniversary - timedelta(days=1)
