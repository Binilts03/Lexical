from datetime import date

import pytest

from app.domain.engagement_setup import (
    ComparativeSource,
    DomainValidationError,
    RoundingBasis,
    financial_year_period,
    terminology_for_constitution,
    validate_comparative_source,
    validate_reporting_period,
    validate_rounding_basis,
)


def test_financial_year_period_uses_indian_april_to_march_dates() -> None:
    period = financial_year_period("2025-26")

    assert period.start == date(2025, 4, 1)
    assert period.end == date(2026, 3, 31)
    assert period.is_short_period is False


def test_custom_short_first_year_period_is_supported() -> None:
    period = validate_reporting_period(date(2025, 8, 15), date(2026, 3, 31), is_first_year=True)

    assert period.is_first_year is True
    assert period.is_short_period is True


def test_comparatives_are_zero_only_for_first_year_entities() -> None:
    assert (
        validate_comparative_source(is_first_year=True, source=ComparativeSource.ZERO_FIRST_YEAR)
        == ComparativeSource.ZERO_FIRST_YEAR
    )

    with pytest.raises(DomainValidationError, match="first year"):
        validate_comparative_source(is_first_year=False, source=ComparativeSource.ZERO_FIRST_YEAR)

    with pytest.raises(DomainValidationError, match="comparative"):
        validate_comparative_source(is_first_year=False, source=ComparativeSource.NONE)


def test_rounding_basis_depends_on_total_income_threshold() -> None:
    validate_rounding_basis(99_99_99_999, RoundingBasis.THOUSANDS)
    validate_rounding_basis(100_00_00_000, RoundingBasis.LAKHS)

    with pytest.raises(DomainValidationError, match="not permitted"):
        validate_rounding_basis(100_00_00_000, RoundingBasis.THOUSANDS)


def test_entity_terminology_changes_by_constitution() -> None:
    partnership = terminology_for_constitution("PARTNERSHIP_REGISTERED")
    llp = terminology_for_constitution("LLP")
    trust = terminology_for_constitution("TRUST_REGISTERED")

    assert partnership.owners_funds_label == "Partners' Funds"
    assert partnership.partners_remuneration_applicable is True
    assert llp.owners_funds_label == "Partners' Funds"
    assert llp.partners_remuneration_applicable is True
    assert trust.owners_funds_label == "Trust Corpus / Trustee Funds"
    assert trust.partners_capital_label is None
    assert trust.partners_remuneration_applicable is False
