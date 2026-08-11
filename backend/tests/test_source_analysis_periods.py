from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.domain.source_analysis import (
    AnalysisError,
    CandidateFact,
    EngagementContext,
    SourceAnalysis,
    SourceFormat,
    SourcePurpose,
    analyze_source,
    canonical_fact_for_label,
    expected_comparative_period,
    sign_analysis,
    verify_analysis_signature,
)


def test_standard_indian_financial_year_has_exact_immediately_preceding_period() -> None:
    context = EngagementContext(
        period_start=date(2025, 4, 1),
        period_end=date(2026, 3, 31),
        entity_name="Example & Co",
        pan="ABCDE1234F",
    )

    period = expected_comparative_period(context)

    assert period.start == date(2024, 4, 1)
    assert period.end == date(2025, 3, 31)


def test_standard_financial_year_rejects_configured_older_or_partial_period() -> None:
    context = EngagementContext(
        period_start=date(2025, 4, 1),
        period_end=date(2026, 3, 31),
        entity_name="Example & Co",
        comparative_period_start=date(2023, 4, 1),
        comparative_period_end=date(2024, 3, 31),
    )

    with pytest.raises(AnalysisError, match="COMPARATIVE_PERIOD_MISMATCH"):
        expected_comparative_period(context)


def test_irregular_period_requires_trusted_comparative_dates() -> None:
    context = EngagementContext(
        period_start=date(2025, 8, 1),
        period_end=date(2026, 3, 31),
        entity_name="Example & Co",
    )

    with pytest.raises(AnalysisError, match="EXPECTED_COMPARATIVE_PERIOD_REQUIRED"):
        expected_comparative_period(context)

    configured = EngagementContext(
        period_start=context.period_start,
        period_end=context.period_end,
        entity_name=context.entity_name,
        comparative_period_start=date(2024, 8, 1),
        comparative_period_end=date(2025, 3, 31),
    )
    period = expected_comparative_period(configured)
    assert (period.start, period.end) == (date(2024, 8, 1), date(2025, 3, 31))


def test_analysis_signature_is_bound_to_actor_engagement_expiry_and_payload() -> None:
    analysis = SourceAnalysis(
        purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
        source_format=SourceFormat.XLSX,
        expected_period=expected_comparative_period(
            EngagementContext(date(2025, 4, 1), date(2026, 3, 31), "Example & Co")
        ),
        facts=(
            CandidateFact(
                key="BS_TOTAL_ASSETS",
                amount=Decimal("1000.00"),
                source_label="Total assets",
                source_locator="Balance Sheet!C12",
            ),
        ),
    )
    expires_at = datetime.now(UTC) + timedelta(minutes=10)
    signature = sign_analysis(
        analysis,
        secret="unit-test-secret",
        tenant_id="tenant-a",
        engagement_id="engagement-a",
        user_id="user-a",
        expires_at=expires_at,
    )

    verified = verify_analysis_signature(
        analysis,
        signature,
        secret="unit-test-secret",
        tenant_id="tenant-a",
        engagement_id="engagement-a",
        user_id="user-a",
        expires_at=expires_at,
        now=expires_at - timedelta(seconds=1),
    )

    assert verified is analysis
    json.dumps(analysis.to_dict())
    with pytest.raises(AnalysisError, match="INVALID_ANALYSIS_SIGNATURE"):
        verify_analysis_signature(
            analysis,
            signature,
            secret="unit-test-secret",
            tenant_id="tenant-a",
            engagement_id="engagement-b",
            user_id="user-a",
            expires_at=expires_at,
        )
    with pytest.raises(AnalysisError, match="ANALYSIS_EXPIRED"):
        verify_analysis_signature(
            analysis,
            signature,
            secret="unit-test-secret",
            tenant_id="tenant-a",
            engagement_id="engagement-a",
            user_id="user-a",
            expires_at=expires_at,
            now=expires_at,
        )


def test_tampering_with_a_candidate_amount_invalidates_signature() -> None:
    analysis = SourceAnalysis(
        purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
        source_format=SourceFormat.XLSX,
        facts=(
            CandidateFact(
                key="PNL_PROFIT_FOR_YEAR",
                amount=Decimal("120.00"),
                source_label="Profit for the year",
                source_locator="Statement of P&L!C20",
            ),
        ),
    )
    expires_at = datetime.now(UTC) + timedelta(minutes=10)
    signature = sign_analysis(
        analysis,
        secret="unit-test-secret",
        tenant_id="tenant-a",
        engagement_id="engagement-a",
        user_id="user-a",
        expires_at=expires_at,
    )
    tampered = SourceAnalysis(
        analysis_id=analysis.analysis_id,
        purpose=analysis.purpose,
        source_format=analysis.source_format,
        facts=(
            CandidateFact(
                key="PNL_PROFIT_FOR_YEAR",
                amount=Decimal("999.00"),
                source_label="Profit for the year",
                source_locator="Statement of P&L!C20",
            ),
        ),
    )

    with pytest.raises(AnalysisError, match="INVALID_ANALYSIS_SIGNATURE"):
        verify_analysis_signature(
            tampered,
            signature,
            secret="unit-test-secret",
            tenant_id="tenant-a",
            engagement_id="engagement-a",
            user_id="user-a",
            expires_at=expires_at,
        )


def test_analysis_payload_round_trips_strictly_for_stateless_commit() -> None:
    analysis = SourceAnalysis(
        purpose=SourcePurpose.PRIOR_FINANCIAL_STATEMENTS,
        source_format=SourceFormat.XLSX,
        expected_period=expected_comparative_period(
            EngagementContext(date(2025, 4, 1), date(2026, 3, 31), "Example & Co")
        ),
        facts=(
            CandidateFact(
                key="BS_TOTAL_ASSETS",
                amount=Decimal("1000.00"),
                source_label="Total assets",
                source_locator="Balance Sheet!C12",
            ),
        ),
    )
    expires_at = datetime.now(UTC) + timedelta(minutes=10)
    signature = sign_analysis(
        analysis,
        secret="unit-test-secret",
        tenant_id="tenant-a",
        engagement_id="engagement-a",
        user_id="user-a",
        expires_at=expires_at,
    )

    decoded = SourceAnalysis.from_dict(json.loads(json.dumps(analysis.to_dict())))

    assert decoded == analysis
    assert (
        verify_analysis_signature(
            decoded,
            signature,
            secret="unit-test-secret",
            tenant_id="tenant-a",
            engagement_id="engagement-a",
            user_id="user-a",
            expires_at=expires_at,
        )
        == analysis
    )
    payload = analysis.to_dict()
    payload["unexpected"] = "not accepted"
    with pytest.raises(AnalysisError, match="INVALID_ANALYSIS_PAYLOAD"):
        SourceAnalysis.from_dict(payload)
    invalid_amount = analysis.to_dict()
    invalid_amount["facts"][0]["amount"] = "not-a-number"
    with pytest.raises(AnalysisError, match="INVALID_ANALYSIS_PAYLOAD"):
        SourceAnalysis.from_dict(invalid_amount)


def test_comparative_fact_registry_is_finite_and_exact() -> None:
    trade_payables = canonical_fact_for_label("Trade payables")
    assert trade_payables is not None
    assert trade_payables.key == "NOTE_9_TOTAL"
    assert canonical_fact_for_label("Trade payable maybe") is None


@pytest.mark.parametrize(
    "source_format",
    [SourceFormat.TALLY_XML, SourceFormat.TALLY_NCE_XML],
)
def test_tally_xml_formats_use_the_ephemeral_current_trial_balance_seam(
    source_format: SourceFormat,
) -> None:
    content = b"""
    <ENVELOPE><BODY>
      <LEDGER><NAME>Cash</NAME><PARENT>Cash-in-Hand</PARENT>
        <CLOSINGBALANCE>-1000</CLOSINGBALANCE></LEDGER>
      <LEDGER><NAME>Capital</NAME><PARENT>Capital Account</PARENT>
        <CLOSINGBALANCE>1000</CLOSINGBALANCE></LEDGER>
    </BODY></ENVELOPE>
    """

    analysis = analyze_source(
        content,
        purpose=SourcePurpose.CURRENT_TRIAL_BALANCE,
        source_format=source_format,
        context=EngagementContext(
            date(2025, 4, 1),
            date(2026, 3, 31),
            "Example & Co",
            entity_constitution="PROPRIETORSHIP",
        ),
    )

    assert [(row.ledger_name, row.closing_balance) for row in analysis.ledgers] == [
        ("Cash", Decimal("-1000.0")),
        ("Capital", Decimal("1000.0")),
    ]
    assert analysis.raw_file_retained is False
