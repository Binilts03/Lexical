from __future__ import annotations

from decimal import Decimal

from .models import AnalysisIssue, IssueSeverity

_UNIT_FACTORS = {
    "hundred": ("HUNDREDS", Decimal("100")),
    "thousand": ("THOUSANDS", Decimal("1000")),
    "lakh": ("LAKHS", Decimal("100000")),
    "million": ("MILLIONS", Decimal("1000000")),
    "crore": ("CRORES", Decimal("10000000")),
}


def detect_presentation_unit(
    text: str,
) -> tuple[str | None, Decimal, tuple[AnalysisIssue, ...]]:
    normalized = text.casefold()
    detected = [token for token in _UNIT_FACTORS if token in normalized]
    if len(detected) > 1:
        return (
            None,
            Decimal("1"),
            (
                AnalysisIssue(
                    code="AMBIGUOUS_PRESENTATION_UNIT",
                    severity=IssueSeverity.HARD_BLOCK,
                    message="More than one presentation unit was detected.",
                ),
            ),
        )
    if detected:
        unit, factor = _UNIT_FACTORS[detected[0]]
        return unit, factor, ()
    if any(token in normalized for token in ("inr", "rupee", "\u20b9")):
        return "FULL_RUPEES", Decimal("1"), ()
    return (
        None,
        Decimal("1"),
        (
            AnalysisIssue(
                code="PRESENTATION_UNIT_NOT_DETECTED",
                severity=IssueSeverity.REVIEW_REQUIRED,
                message=(
                    "The source does not state a unit; INR/full rupees is only a proposed default."
                ),
            ),
        ),
    )


def validate_inr_currency(text: str) -> tuple[AnalysisIssue, ...]:
    normalized = text.casefold()
    foreign_markers = (" usd", "us$", "$", " eur", "€", " gbp", "£")
    if any(marker in normalized for marker in foreign_markers):
        return (
            AnalysisIssue(
                code="SOURCE_CURRENCY_MISMATCH",
                severity=IssueSeverity.HARD_BLOCK,
                message="The source currency is not unambiguously INR.",
            ),
        )
    return ()
