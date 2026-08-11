from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import source_analysis as source_analysis_api
from app.api.auth import create_access_token
from app.core.config import get_settings
from app.domain.source_analysis.validation import comparative_fact_completeness
from app.main import app
from app.persistence.models import (
    Base,
    ClassificationConfidence,
    ClassificationSource,
    ClientEntity,
    ComparativeSourceVersion,
    ComparativeVersionStatus,
    Engagement,
    EngagementStatus,
    EngagementWorkflowEvent,
    IngestionStatus,
    LedgerClassification,
    NormalizedLedger,
    RawIngestion,
    SourceChannel,
    Tenant,
    User,
    UserRole,
)
from app.persistence.session import get_session

OLDER_PERIOD_SENTINEL = 987_654_321


@dataclass(frozen=True)
class ComparativeActors:
    tenant_id: UUID
    engagement_id: UUID
    processor: User
    reviewer: User


def test_comparative_analysis_selects_exact_predecessor_and_never_crosses_older_amount(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        response = _analyze_comparatives(
            client,
            seeded,
            _comparative_financial_statements_xlsx(),
        )

    assert response.status_code == 200, response.text
    payload = response.json()
    analysis = payload["analysis"]
    assert analysis["raw_file_retained"] is False
    assert analysis["purpose"] == "PRIOR_FINANCIAL_STATEMENTS"
    assert analysis["source_format"] == "XLSX"
    assert analysis["expected_period"]["start"] == "2024-04-01"
    assert analysis["expected_period"]["end"] == "2025-03-31"
    assert analysis["selected_period"]["start"] == "2024-04-01"
    assert analysis["selected_period"]["end"] == "2025-03-31"
    assert analysis["period_expansion_confirmation_required"] is False
    assert any("2023" in label or "2024" in label for label in analysis["ignored_period_labels"])
    assert analysis["facts"]
    assert str(OLDER_PERIOD_SENTINEL) not in json.dumps(payload, sort_keys=True)
    assert session.scalars(select(ComparativeSourceVersion)).all() == []
    assert session.scalars(select(RawIngestion)).all() == []
    assert list(tmp_path.rglob("*")) == []


def test_pdf_analysis_is_disabled_before_untrusted_content_reaches_parser(
    monkeypatch,
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    def parser_must_not_run(*_args, **_kwargs):
        raise AssertionError("PDF must be rejected at the API seam")

    monkeypatch.setattr(source_analysis_api, "analyze_source", parser_must_not_run)
    with _client(session, tmp_path) as client:
        response = client.post(
            f"/engine/engagements/{seeded.engagement_id}/source-analysis",
            params={
                "preprocessing_acknowledged": "true",
                "purpose": "PRIOR_FINANCIAL_STATEMENTS",
                "source_format": "PDF",
            },
            headers={
                "Authorization": f"Bearer {create_access_token(seeded.processor)}",
                "Content-Type": "application/pdf",
            },
            content=b"%PDF-1.7 untrusted content",
        )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "PDF_ANALYSIS_UNAVAILABLE"
    assert session.scalars(select(ComparativeSourceVersion)).all() == []
    assert session.scalars(select(RawIngestion)).all() == []
    assert list(tmp_path.rglob("*")) == []


def test_comparative_commit_requires_exact_declaration_and_reason_for_every_edit(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        analyzed = _analyze_comparatives(
            client,
            seeded,
            _comparative_financial_statements_xlsx(fy_labels=True),
        )
        assert analyzed.status_code == 200, analyzed.text
        payload = analyzed.json()

        unconfirmed_expansion = client.post(
            f"/engine/engagements/{seeded.engagement_id}/source-analysis/commit",
            headers={"Authorization": f"Bearer {create_access_token(seeded.processor)}"},
            json={
                "analysis_token": payload["analysis_token"],
                "declaration": _comparative_declaration(),
                "ledger_decisions": [],
                "fact_decisions": [
                    {
                        "fact_id": fact["fact_id"],
                        "accepted_amount": fact["proposed_amount"],
                        "excluded": False,
                    }
                    for fact in payload["analysis"]["facts"]
                ],
            },
        )

        missing_dates = _commit_comparatives(
            client,
            seeded,
            payload,
            declaration="I confirm the previous figures are correct.",
        )
        edited_without_reason = _commit_comparatives(
            client,
            seeded,
            payload,
            declaration=_comparative_declaration(),
            edit_first_fact=True,
        )

    assert missing_dates.status_code == 422
    assert unconfirmed_expansion.status_code == 422
    assert "exact dates" in unconfirmed_expansion.text.lower()
    assert edited_without_reason.status_code == 422
    assert "reason" in edited_without_reason.text.lower()
    assert session.scalars(select(ComparativeSourceVersion)).all() == []


def test_comparative_commit_persists_immutable_confirmed_facts_but_no_fake_ledgers(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        analyzed = _analyze_comparatives(
            client,
            seeded,
            _comparative_financial_statements_xlsx(),
        )
        assert analyzed.status_code == 200, analyzed.text
        committed = _commit_comparatives(
            client,
            seeded,
            analyzed.json(),
            declaration=_comparative_declaration(),
        )
        reviewer_state = client.get(
            f"/engine/engagements/{seeded.engagement_id}/state",
            headers={"Authorization": f"Bearer {create_access_token(seeded.reviewer)}"},
        )

    assert committed.status_code == 200, committed.text
    assert reviewer_state.status_code == 200, reviewer_state.text
    version = session.scalar(select(ComparativeSourceVersion))
    assert version is not None
    assert version.tenant_id == seeded.tenant_id
    assert version.engagement_id == seeded.engagement_id
    assert version.version_number == 1
    assert version.status == ComparativeVersionStatus.PREPARER_CONFIRMED
    assert version.prepared_by == seeded.processor.user_id
    assert version.expected_period_start == date(2024, 4, 1)
    assert version.expected_period_end == date(2025, 3, 31)
    assert version.selected_period_start == date(2024, 4, 1)
    assert version.selected_period_end == date(2025, 3, 31)
    assert version.currency == "INR"
    assert version.normalized_sha256_hex
    assert len(version.normalized_sha256_hex) == 64
    assert version.facts_json
    assert version.edits_json
    assert all(item["action"] == "ACCEPTED" for item in version.edits_json)
    review_payload = reviewer_state.json()["source_data"]["comparative_source_version"]
    assert review_payload["facts"]
    assert review_payload["validations"] == version.validations_json
    assert review_payload["expected_period"] == {
        "start": "2024-04-01",
        "end": "2025-03-31",
    }
    assert review_payload["selected_period"] == review_payload["expected_period"]
    assert review_payload["completeness"]["is_complete"] is True
    assert review_payload["completeness"]["missing_targets"] == []
    assert review_payload["review_items"]
    assert all(
        isinstance(item.get("accepted_amount"), str) for item in review_payload["review_items"]
    )
    assert all(
        item.get("proposed_amount") == item.get("accepted_amount")
        for item in review_payload["review_items"]
    )
    assert all(item["excluded"] is False for item in review_payload["review_items"])
    assert review_payload["exceptions"] == []
    assert "source_location" not in json.dumps(review_payload)
    assert "file_name" not in json.dumps(review_payload)
    assert "object_key" not in json.dumps(review_payload)
    assert str(OLDER_PERIOD_SENTINEL) not in json.dumps(
        {
            "facts": version.facts_json,
            "edits": version.edits_json,
            "validations": version.validations_json,
        },
        sort_keys=True,
    )
    assert session.scalars(select(NormalizedLedger)).all() == []
    assert session.scalars(select(RawIngestion)).all() == []


def test_unmapped_material_line_requires_explicit_mapping_or_exclusion(tmp_path: Path) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        analyzed = _analyze_comparatives(
            client,
            seeded,
            _comparative_financial_statements_xlsx(include_unmapped=True),
        )
        assert analyzed.status_code == 200, analyzed.text
        payload = analyzed.json()
        unmapped = payload["analysis"]["unmapped_lines"]
        assert len(unmapped) == 1
        mapped_decisions = [
            {
                "fact_id": fact["fact_id"],
                "accepted_amount": fact["proposed_amount"],
                "excluded": False,
                "target_code": fact["target_code"],
                "reason": None,
            }
            for fact in payload["analysis"]["facts"]
        ]
        mapped_decisions.append(
            {
                "fact_id": unmapped[0]["fact_id"],
                "accepted_amount": unmapped[0]["proposed_amount"],
                "excluded": False,
                "target_code": "NOTE_3_TOTAL",
                "reason": "Mapped to the owners' funds note after preparer review.",
            }
        )
        committed = client.post(
            f"/engine/engagements/{seeded.engagement_id}/source-analysis/commit",
            headers={"Authorization": f"Bearer {create_access_token(seeded.processor)}"},
            json={
                "analysis_token": payload["analysis_token"],
                "declaration": _comparative_declaration(),
                "ledger_decisions": [],
                "fact_decisions": mapped_decisions,
                "period_expansion_confirmed": True,
            },
        )

    assert committed.status_code == 200, committed.text
    version = session.scalar(select(ComparativeSourceVersion))
    assert version is not None
    assert any(row["key"] == "NOTE_3_TOTAL" for row in version.facts_json)
    assert any(row["action"] == "MAPPED" for row in version.edits_json)
    assert list(tmp_path.rglob("*")) == []


def test_reviewer_evidence_shows_before_after_edits_and_exclusions(tmp_path: Path) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        analyzed = _analyze_comparatives(
            client,
            seeded,
            _comparative_financial_statements_xlsx(),
        )
        assert analyzed.status_code == 200, analyzed.text
        payload = analyzed.json()
        decisions = [
            {
                "fact_id": fact["fact_id"],
                "accepted_amount": fact["proposed_amount"],
                "excluded": False,
                "reason": None,
            }
            for fact in payload["analysis"]["facts"]
        ]
        decisions[0]["accepted_amount"] = str(Decimal(decisions[0]["accepted_amount"]) + 1)
        decisions[0]["reason"] = "Agreed corrected owners' funds to the signed statements."
        decisions[1]["accepted_amount"] = None
        decisions[1]["excluded"] = True
        decisions[1]["reason"] = "Duplicate liabilities subtotal excluded from review facts."
        committed = client.post(
            f"/engine/engagements/{seeded.engagement_id}/source-analysis/commit",
            headers={"Authorization": f"Bearer {create_access_token(seeded.processor)}"},
            json={
                "analysis_token": payload["analysis_token"],
                "declaration": _comparative_declaration(),
                "fact_decisions": decisions,
                "period_expansion_confirmed": True,
            },
        )
        assert committed.status_code == 200, committed.text
        state = client.get(
            f"/engine/engagements/{seeded.engagement_id}/state",
            headers={"Authorization": f"Bearer {create_access_token(seeded.reviewer)}"},
        )

    assert state.status_code == 200, state.text
    evidence = state.json()["source_data"]["comparative_source_version"]
    edited = next(item for item in evidence["review_items"] if item["edited"])
    excluded = next(item for item in evidence["review_items"] if item["excluded"])
    assert edited["proposed_amount"] == "600"
    assert edited["accepted_amount"] == "601"
    assert edited["reason"] == "Agreed corrected owners' funds to the signed statements."
    assert excluded["proposed_amount"] == "400"
    assert excluded["accepted_amount"] is None
    assert excluded["reason"] == "Duplicate liabilities subtotal excluded from review facts."
    assert evidence["exceptions"] == [edited, excluded]


def test_comparative_version_requires_independent_assigned_reviewer_for_approval(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        version_id = _analyze_commit_and_get_version(client, session, seeded)
        submitted = _version_action(
            client,
            seeded,
            version_id,
            "submit",
            seeded.processor,
            "Ready for independent review.",
        )
        self_approval = _version_action(
            client,
            seeded,
            version_id,
            "approve",
            seeded.processor,
            "I prepared this version.",
        )
        approved = _version_action(
            client,
            seeded,
            version_id,
            "approve",
            seeded.reviewer,
            "Compared to the final prior-period statements.",
        )

    assert submitted.status_code == 200, submitted.text
    assert self_approval.status_code == 403
    assert approved.status_code == 200, approved.text
    session.expire_all()
    version = session.get(ComparativeSourceVersion, version_id)
    assert version is not None
    assert version.status == ComparativeVersionStatus.REVIEWER_APPROVED
    assert version.reviewed_by == seeded.reviewer.user_id
    assert version.reviewed_at is not None
    assert version.review_comment == "Compared to the final prior-period statements."


def test_reviewer_cannot_approve_a_submitted_version_that_is_no_longer_complete(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        version_id = _analyze_commit_and_get_version(client, session, seeded)
        submitted = _version_action(
            client,
            seeded,
            version_id,
            "submit",
            seeded.processor,
            "Ready for independent review.",
        )
        assert submitted.status_code == 200, submitted.text
        version = session.get(ComparativeSourceVersion, version_id)
        assert version is not None
        version.facts_json = [row for row in version.facts_json if row["key"] != "BS_OWNERS_FUNDS"]
        session.commit()

        response = _version_action(
            client,
            seeded,
            version_id,
            "approve",
            seeded.reviewer,
            "Reviewed the submitted evidence.",
        )
        returned = _version_action(
            client,
            seeded,
            version_id,
            "return",
            seeded.reviewer,
            "The submitted comparative set is incomplete.",
        )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INCOMPLETE_COMPARATIVE_SET"
    assert returned.status_code == 200, returned.text


def test_comparative_completeness_rejects_a_single_accepted_fact() -> None:
    facts = [{"fact_id": "0:BS_TOTAL_ASSETS", "key": "BS_TOTAL_ASSETS", "amount": "100"}]
    evidence = [
        {
            "fact_id": "0:BS_TOTAL_ASSETS",
            "action": "ACCEPTED",
            "target_code": "BS_TOTAL_ASSETS",
            "proposed_amount": "100",
            "accepted_amount": "100",
            "reason": None,
        }
    ]

    complete, missing = comparative_fact_completeness(facts, evidence)

    assert complete is False
    assert "PNL_TOTAL_INCOME" in missing
    assert "AT_LEAST_ONE_NOTE_TOTAL" in missing


def test_reviewer_cannot_approve_when_a_nonzero_face_fact_loses_its_note_total(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        version_id = _analyze_commit_and_get_version(client, session, seeded)
        submitted = _version_action(
            client,
            seeded,
            version_id,
            "submit",
            seeded.processor,
            "Ready for independent review.",
        )
        assert submitted.status_code == 200, submitted.text
        version = session.get(ComparativeSourceVersion, version_id)
        assert version is not None
        version.facts_json = [row for row in version.facts_json if row["key"] != "NOTE_17_TOTAL"]
        session.commit()

        response = _version_action(
            client,
            seeded,
            version_id,
            "approve",
            seeded.reviewer,
            "Reviewed the submitted evidence.",
        )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "INCOMPLETE_COMPARATIVE_SET"


def test_material_engagement_note_requires_its_comparative_total(tmp_path: Path) -> None:
    session = _session()
    seeded = _seed_engagement(session)
    _seed_material_classification(session, seeded, "NOTE_9_TRADE_PAYABLES")

    with _client(session, tmp_path) as client:
        version_id = _analyze_commit_and_get_version(client, session, seeded)
        state = client.get(
            f"/engine/engagements/{seeded.engagement_id}/state",
            headers={"Authorization": f"Bearer {create_access_token(seeded.reviewer)}"},
        )
        submitted = _version_action(
            client,
            seeded,
            version_id,
            "submit",
            seeded.processor,
            "Ready for independent review.",
        )

    assert state.status_code == 200, state.text
    completeness = state.json()["source_data"]["comparative_source_version"]["completeness"]
    assert completeness["is_complete"] is False
    assert "NOTE_9_TOTAL" in completeness["missing_targets"]
    assert submitted.status_code == 422
    assert submitted.json()["detail"]["code"] == "INCOMPLETE_COMPARATIVE_SET"


def test_engagement_dates_cannot_change_after_comparative_confirmation(tmp_path: Path) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        _analyze_commit_and_get_version(client, session, seeded)
        response = client.patch(
            f"/engine/engagements/{seeded.engagement_id}",
            headers={"Authorization": f"Bearer {create_access_token(seeded.reviewer)}"},
            json={"period_start": "2026-04-01", "period_end": "2027-03-31"},
        )

    assert response.status_code == 409
    assert "comparative" in response.text.lower()


@pytest.mark.parametrize("checkpoint", ["submit", "approve"])
def test_comparative_submit_and_approval_recompute_the_current_expected_period(
    checkpoint: str,
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        version_id = _analyze_commit_and_get_version(client, session, seeded)
        if checkpoint == "approve":
            submitted = _version_action(
                client,
                seeded,
                version_id,
                "submit",
                seeded.processor,
                "Ready for independent review.",
            )
            assert submitted.status_code == 200, submitted.text

        engagement = session.get(Engagement, seeded.engagement_id)
        assert engagement is not None
        engagement.period_start = date(2026, 4, 1)
        engagement.period_end = date(2027, 3, 31)
        session.commit()

        response = _version_action(
            client,
            seeded,
            version_id,
            checkpoint,
            seeded.processor if checkpoint == "submit" else seeded.reviewer,
            "Reviewed against the current engagement period.",
        )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "COMPARATIVE_PERIOD_MISMATCH"


def test_switching_to_first_year_clears_active_imported_comparatives(tmp_path: Path) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        version_id = _analyze_commit_and_get_version(client, session, seeded)
        response = client.put(
            f"/engine/engagements/{seeded.engagement_id}/state",
            headers={"Authorization": f"Bearer {create_access_token(seeded.processor)}"},
            json={"comparative_source": "ZERO_FIRST_YEAR", "is_first_year": True},
        )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["entity"]["comparative_period"]["source"] == "ZERO_FIRST_YEAR"
    assert payload["source_data"]["comparative_source_version"] is None
    assert "total_assets_py" not in payload["statements"]["balance_sheet"]
    assert "total_owners_funds_and_liabilities_py" not in payload["statements"]["balance_sheet"]
    version = session.get(ComparativeSourceVersion, version_id)
    assert version is not None
    assert version.status == ComparativeVersionStatus.SUPERSEDED


def test_imported_comparative_statement_amounts_remain_exact_decimal_strings(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)
    exact_total = "9007199254740993.25"

    with _client(session, tmp_path) as client:
        analyzed = _analyze_comparatives(
            client,
            seeded,
            _comparative_financial_statements_xlsx(),
        )
        assert analyzed.status_code == 200, analyzed.text
        payload = analyzed.json()
        decisions = []
        for fact in payload["analysis"]["facts"]:
            accepted = (
                exact_total
                if fact["target_code"]
                in {"BS_TOTAL_ASSETS", "BS_TOTAL_OWNERS_FUNDS_AND_LIABILITIES"}
                else fact["proposed_amount"]
            )
            decisions.append(
                {
                    "fact_id": fact["fact_id"],
                    "accepted_amount": accepted,
                    "excluded": False,
                    "reason": (
                        "Agreed exact total to the signed prior statements."
                        if accepted != fact["proposed_amount"]
                        else None
                    ),
                }
            )
        committed = client.post(
            f"/engine/engagements/{seeded.engagement_id}/source-analysis/commit",
            headers={"Authorization": f"Bearer {create_access_token(seeded.processor)}"},
            json={
                "analysis_token": payload["analysis_token"],
                "declaration": _comparative_declaration(),
                "fact_decisions": decisions,
                "period_expansion_confirmed": True,
            },
        )

    assert committed.status_code == 200, committed.text
    balance_sheet = committed.json()["statements"]["balance_sheet"]
    assert balance_sheet["total_assets_py"] == exact_total
    assert balance_sheet["total_owners_funds_and_liabilities_py"] == exact_total


def test_established_standard_engagement_derives_expected_period_and_blocks_wrong_override(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        derived = client.get(
            f"/engine/engagements/{seeded.engagement_id}/state",
            headers={"Authorization": f"Bearer {create_access_token(seeded.reviewer)}"},
        )
        engagement = session.get(Engagement, seeded.engagement_id)
        assert engagement is not None
        engagement.comparative_period_start = date(2023, 4, 1)
        engagement.comparative_period_end = date(2024, 3, 31)
        session.commit()
        wrong = client.get(
            f"/engine/engagements/{seeded.engagement_id}/state",
            headers={"Authorization": f"Bearer {create_access_token(seeded.reviewer)}"},
        )

    assert derived.status_code == 200, derived.text
    assert derived.json()["entity"]["comparative_period"]["start"] == "2024-04-01"
    assert derived.json()["entity"]["comparative_period"]["end"] == "2025-03-31"
    assert wrong.status_code == 200, wrong.text
    assert wrong.json()["entity"]["comparative_period"]["start"] is None
    assert any(
        blocker["code"] == "COMPARATIVE_PERIOD_MISMATCH"
        for blocker in wrong.json()["validations"]["hard_blockers"]
    )


def test_assigned_reviewer_can_return_submitted_comparative_version(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        version_id = _analyze_commit_and_get_version(client, session, seeded)
        submitted = _version_action(
            client,
            seeded,
            version_id,
            "submit",
            seeded.processor,
            "Ready for review.",
        )
        returned = _version_action(
            client,
            seeded,
            version_id,
            "return",
            seeded.reviewer,
            "The note totals do not agree to the face statements.",
        )

    assert submitted.status_code == 200, submitted.text
    assert returned.status_code == 200, returned.text
    session.expire_all()
    version = session.get(ComparativeSourceVersion, version_id)
    assert version is not None
    assert version.status == ComparativeVersionStatus.CHANGES_REQUESTED
    assert version.reviewed_by == seeded.reviewer.user_id
    assert version.review_comment == "The note totals do not agree to the face statements."


def test_later_comparative_confirmation_supersedes_prior_version_and_invalidates_approval(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        first_id = _analyze_commit_and_get_version(client, session, seeded)
        assert (
            _version_action(
                client,
                seeded,
                first_id,
                "submit",
                seeded.processor,
                "Ready for review.",
            ).status_code
            == 200
        )
        assert (
            _version_action(
                client,
                seeded,
                first_id,
                "approve",
                seeded.reviewer,
                "Approved.",
            ).status_code
            == 200
        )

        engagement = session.get(Engagement, seeded.engagement_id)
        assert engagement is not None
        engagement.status = EngagementStatus.IN_REVIEW
        engagement.approved_by = seeded.reviewer.user_id
        engagement.approved_at = datetime.now(UTC)
        session.commit()

        analyzed_again = _analyze_comparatives(
            client,
            seeded,
            _comparative_financial_statements_xlsx(),
        )
        assert analyzed_again.status_code == 200, analyzed_again.text
        committed_again = _commit_comparatives(
            client,
            seeded,
            analyzed_again.json(),
            declaration=_comparative_declaration(),
        )

    assert committed_again.status_code == 200, committed_again.text
    session.expire_all()
    versions = session.scalars(
        select(ComparativeSourceVersion).order_by(ComparativeSourceVersion.version_number)
    ).all()
    assert len(versions) == 2
    assert versions[0].version_id == first_id
    assert versions[0].status == ComparativeVersionStatus.SUPERSEDED
    assert versions[1].version_number == 2
    assert versions[1].status == ComparativeVersionStatus.PREPARER_CONFIRMED
    assert versions[1].supersedes_version_id == first_id
    engagement = session.get(Engagement, seeded.engagement_id)
    assert engagement is not None
    assert engagement.approved_by is None
    assert engagement.approved_at is None
    assert any(
        event.action in {"COMPARATIVE_CONFIRMED", "COMPARATIVE_SUPERSEDED"}
        for event in session.scalars(
            select(EngagementWorkflowEvent).where(
                EngagementWorkflowEvent.engagement_id == seeded.engagement_id
            )
        )
    )


def _analyze_commit_and_get_version(
    client: TestClient,
    session: Session,
    seeded: ComparativeActors,
) -> UUID:
    analyzed = _analyze_comparatives(
        client,
        seeded,
        _comparative_financial_statements_xlsx(),
    )
    assert analyzed.status_code == 200, analyzed.text
    committed = _commit_comparatives(
        client,
        seeded,
        analyzed.json(),
        declaration=_comparative_declaration(),
    )
    assert committed.status_code == 200, committed.text
    version = session.scalar(
        select(ComparativeSourceVersion)
        .where(ComparativeSourceVersion.engagement_id == seeded.engagement_id)
        .order_by(ComparativeSourceVersion.version_number.desc())
    )
    assert version is not None
    return version.version_id


def _analyze_comparatives(
    client: TestClient,
    seeded: ComparativeActors,
    content: bytes,
):
    return client.post(
        f"/engine/engagements/{seeded.engagement_id}/source-analysis",
        params={
            "preprocessing_acknowledged": "true",
            "purpose": "PRIOR_FINANCIAL_STATEMENTS",
            "source_format": "XLSX",
        },
        headers={
            "Authorization": f"Bearer {create_access_token(seeded.processor)}",
            "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        },
        content=content,
    )


def _commit_comparatives(
    client: TestClient,
    seeded: ComparativeActors,
    analysis_response: dict,
    *,
    declaration: str,
    edit_first_fact: bool = False,
):
    fact_decisions = []
    for index, fact in enumerate(analysis_response["analysis"]["facts"]):
        proposed = fact["proposed_amount"]
        fact_decisions.append(
            {
                "fact_id": fact["fact_id"],
                "accepted_amount": (
                    str(Decimal(proposed) + 1) if edit_first_fact and index == 0 else proposed
                ),
                "excluded": False,
                "reason": None,
            }
        )
    return client.post(
        f"/engine/engagements/{seeded.engagement_id}/source-analysis/commit",
        headers={"Authorization": f"Bearer {create_access_token(seeded.processor)}"},
        json={
            "analysis_token": analysis_response["analysis_token"],
            "declaration": declaration,
            "ledger_decisions": [],
            "fact_decisions": fact_decisions,
            "period_expansion_confirmed": True,
        },
    )


def _version_action(
    client: TestClient,
    seeded: ComparativeActors,
    version_id: UUID,
    action: str,
    actor: User,
    comment: str,
):
    return client.post(
        (
            f"/engine/engagements/{seeded.engagement_id}/"
            f"comparative-source-versions/{version_id}/{action}"
        ),
        headers={"Authorization": f"Bearer {create_access_token(actor)}"},
        json={"comment": comment},
    )


def _comparative_declaration() -> str:
    return (
        "I confirm these corresponding figures are for 1 April 2024 to "
        "31 March 2025 and agree to the final prior-period financial statements."
    )


def _comparative_financial_statements_xlsx(
    *, include_unmapped: bool = False, fy_labels: bool = False
) -> bytes:
    workbook = Workbook()
    balance_sheet = workbook.active
    balance_sheet.title = "Balance Sheet"
    balance_sheet.append(["M/s Comparative Test Traders"])
    balance_sheet.append(["Balance Sheet"])
    balance_sheet.append(
        [
            "Particulars",
            "FY 2024-25" if fy_labels else "As at 31 March 2025",
            "FY 2023-24" if fy_labels else "As at 31 March 2024",
        ]
    )
    balance_sheet.append(["Owners' funds", 600, OLDER_PERIOD_SENTINEL - 400])
    balance_sheet.append(["Liabilities", 400, 400])
    balance_sheet.append(["Total owners' funds and liabilities", 1000, OLDER_PERIOD_SENTINEL])
    balance_sheet.append(["Assets", 1000, OLDER_PERIOD_SENTINEL])
    balance_sheet.append(["Total assets", 1000, OLDER_PERIOD_SENTINEL])
    balance_sheet.append(["Cash and cash equivalents", 200, 100])
    balance_sheet.append(["Note 17 total", 200, 100])
    if include_unmapped:
        balance_sheet.append(["Sundry statutory reserve", 10, 5])

    profit_and_loss = workbook.create_sheet("Statement of Profit and Loss")
    profit_and_loss.append(["M/s Comparative Test Traders"])
    profit_and_loss.append(["Statement of Profit and Loss"])
    profit_and_loss.append(
        [
            "Particulars",
            "FY 2024-25" if fy_labels else "1 April 2024 to 31 March 2025",
            "FY 2023-24" if fy_labels else "1 April 2023 to 31 March 2024",
        ]
    )
    profit_and_loss.append(["Revenue", 1500, OLDER_PERIOD_SENTINEL])
    profit_and_loss.append(["Note 19 total", 1500, OLDER_PERIOD_SENTINEL])
    profit_and_loss.append(["Total income", 1500, OLDER_PERIOD_SENTINEL])
    profit_and_loss.append(["Expenses", 1200, OLDER_PERIOD_SENTINEL - 1])
    profit_and_loss.append(["Profit before tax", 300, 1])
    profit_and_loss.append(["Tax expense", 0, 0])
    profit_and_loss.append(["Profit for the year", 300, 1])

    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def _seed_engagement(session: Session) -> ComparativeActors:
    tenant_id = uuid4()
    processor = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email=f"comparative-processor-{uuid4().hex[:8]}@example.test",
        name="Comparative Processor",
        role=UserRole.PROCESSOR,
    )
    reviewer = User(
        user_id=uuid4(),
        tenant_id=tenant_id,
        email=f"comparative-reviewer-{uuid4().hex[:8]}@example.test",
        name="Comparative Reviewer",
        role=UserRole.REVIEWER,
    )
    entity_id = uuid4()
    engagement_id = uuid4()
    session.add_all(
        [
            Tenant(tenant_id=tenant_id, firm_name="Comparative Test Firm"),
            processor,
            reviewer,
            ClientEntity(
                entity_id=entity_id,
                tenant_id=tenant_id,
                name="M/s Comparative Test Traders",
                constitution="PROPRIETORSHIP",
                pan="ABCDE1234F",
            ),
            Engagement(
                engagement_id=engagement_id,
                tenant_id=tenant_id,
                entity_id=entity_id,
                period_start=date(2025, 4, 1),
                period_end=date(2026, 3, 31),
                created_by=processor.user_id,
                assigned_processor_id=processor.user_id,
                assigned_reviewer_id=reviewer.user_id,
            ),
        ]
    )
    session.commit()
    return ComparativeActors(tenant_id, engagement_id, processor, reviewer)


def _seed_material_classification(
    session: Session,
    seeded: ComparativeActors,
    icai_note: str,
) -> None:
    ingestion = RawIngestion(
        ingestion_id=uuid4(),
        tenant_id=seeded.tenant_id,
        engagement_id=seeded.engagement_id,
        source_channel=SourceChannel.TALLY_XML,
        status=IngestionStatus.VALIDATED,
        imported_by=seeded.processor.user_id,
    )
    ledger = NormalizedLedger(
        ledger_id=uuid4(),
        ingestion_id=ingestion.ingestion_id,
        tenant_id=seeded.tenant_id,
        engagement_id=seeded.engagement_id,
        ledger_name="Material classified balance",
        closing_balance=Decimal("100"),
    )
    classification = LedgerClassification(
        ledger_id=ledger.ledger_id,
        tenant_id=seeded.tenant_id,
        engagement_id=seeded.engagement_id,
        ledger_name=ledger.ledger_name,
        icai_note=icai_note,
        confidence=ClassificationConfidence.HIGH,
        classification_source=ClassificationSource.USER_MANUAL,
        confirmed=True,
        requires_review=False,
        reason="Sanitized applicability fixture.",
        closing_balance=ledger.closing_balance,
        balance_nature="CREDIT",
    )
    session.add_all([ingestion, ledger, classification])
    session.commit()


class _client:
    def __init__(self, session: Session, upload_root: Path) -> None:
        self.session = session
        self.upload_root = upload_root
        self.client: TestClient | None = None
        self.original_upload_root = get_settings().local_upload_root

    def __enter__(self) -> TestClient:
        def override_session() -> Iterator[Session]:
            yield self.session

        get_settings().local_upload_root = str(self.upload_root)
        app.dependency_overrides[get_session] = override_session
        self.client = TestClient(app)
        return self.client

    def __exit__(self, *_args) -> None:
        if self.client is not None:
            self.client.close()
        app.dependency_overrides.clear()
        get_settings().local_upload_root = self.original_upload_root


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()
