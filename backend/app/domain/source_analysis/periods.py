from __future__ import annotations

from datetime import date
from typing import cast

from .models import AnalysisError, EngagementContext, ReportingPeriod


def expected_comparative_period(context: EngagementContext) -> ReportingPeriod:
    configured = (context.comparative_period_start, context.comparative_period_end)
    if all(configured):
        comparative_start = cast(date, context.comparative_period_start)
        comparative_end = cast(date, context.comparative_period_end)
        if comparative_end < comparative_start:
            raise AnalysisError(
                "INVALID_COMPARATIVE_PERIOD",
                "The comparative period end cannot precede its start.",
            )
        if comparative_end >= context.period_start:
            raise AnalysisError(
                "INVALID_COMPARATIVE_PERIOD",
                "The configured comparative period must end before the current period starts.",
            )
        return ReportingPeriod(comparative_start, comparative_end)
    if any(configured):
        raise AnalysisError(
            "EXPECTED_COMPARATIVE_PERIOD_REQUIRED",
            "Both comparative-period dates are required.",
        )
    if _is_standard_indian_financial_year(context.period_start, context.period_end):
        return ReportingPeriod(
            date(context.period_start.year - 1, 4, 1),
            date(context.period_end.year - 1, 3, 31),
        )
    raise AnalysisError(
        "EXPECTED_COMPARATIVE_PERIOD_REQUIRED",
        "Short or irregular engagements require explicit comparative-period dates.",
    )


def _is_standard_indian_financial_year(start: date, end: date) -> bool:
    return start == date(start.year, 4, 1) and end == date(start.year + 1, 3, 31)
