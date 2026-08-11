from __future__ import annotations

from decimal import Decimal

from app.domain.imports.models import ImportHardBlock, Severity
from app.domain.imports.tally_xml import parse_tally_import

from .models import (
    AnalysisError,
    AnalysisIssue,
    CandidateLedger,
    EngagementContext,
    IssueSeverity,
    ReportingPeriod,
    SourceAnalysis,
    SourceFormat,
    SourcePurpose,
)
from .validation import validate_trial_balance


def analyze_tally_xml(
    content: bytes,
    *,
    purpose: SourcePurpose,
    source_format: SourceFormat,
    context: EngagementContext,
) -> SourceAnalysis:
    if purpose != SourcePurpose.CURRENT_TRIAL_BALANCE:
        raise AnalysisError(
            "UNSUPPORTED_TALLY_PURPOSE",
            "Tally XML is supported only as a current trial-balance source.",
        )
    try:
        result = parse_tally_import(
            engagement_period_end=context.period_end,
            entity_constitution=context.entity_constitution,
            **(
                {"nce_xml": content}
                if source_format == SourceFormat.TALLY_NCE_XML
                else {"trial_balance_xml": content}
            ),
        )
    except ImportHardBlock as exc:
        raise AnalysisError(exc.issue.code, exc.issue.message) from exc
    ledgers = tuple(
        CandidateLedger(
            ledger_name=row.ledger_name,
            source_parent_group=row.source_parent_group,
            source_account_type=row.source_account_type,
            opening_balance=(
                None if row.opening_balance is None else Decimal(str(row.opening_balance))
            ),
            closing_balance=Decimal(str(row.closing_balance)),
        )
        for row in result.ledgers
    )
    issues = [
        AnalysisIssue(
            code=issue.code,
            severity=(
                IssueSeverity.HARD_BLOCK
                if issue.severity == Severity.HARD_BLOCK
                else IssueSeverity.REVIEW_REQUIRED
                if issue.severity == Severity.WARNING
                else IssueSeverity.INFORMATION
            ),
            message=issue.message,
            difference=(None if issue.difference is None else Decimal(str(issue.difference))),
        )
        for issue in result.issues
    ]
    issues.extend(validate_trial_balance(ledgers))
    return SourceAnalysis(
        purpose=purpose,
        source_format=source_format,
        expected_period=ReportingPeriod(context.period_start, context.period_end),
        selected_period=ReportingPeriod(context.period_start, context.period_end),
        ledgers=ledgers,
        issues=tuple(issues),
        detected_unit="FULL_RUPEES",
    )
