from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import source_analysis as source_analysis_api
from app.api.auth import create_access_token
from app.application import source_analysis as source_analysis_application
from app.core.config import get_settings
from app.domain.source_analysis import (
    CandidateLedger,
    ReportingPeriod,
    SourceAnalysis,
    SourceFormat,
    SourcePurpose,
)
from app.main import app
from app.persistence.models import (
    Base,
    ClientEntity,
    ComparativeSourceVersion,
    Engagement,
    EngagementStatus,
    IngestionProcessingJob,
    NormalizedLedger,
    RawIngestion,
    RawIngestionSourceFile,
    Tenant,
    User,
    UserRole,
)
from app.persistence.session import get_session


@dataclass(frozen=True)
class SeededEngagement:
    tenant_id: UUID
    engagement_id: UUID
    processor: User
    reviewer: User


def test_source_analysis_requires_authenticated_assigned_preparer_and_mutable_engagement(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)
    workbook = _trial_balance_xlsx()

    with _client(session, tmp_path) as client:
        anonymous = _analyze(client, seeded.engagement_id, workbook)
        reviewer = _analyze(
            client,
            seeded.engagement_id,
            workbook,
            actor=seeded.reviewer,
        )

        engagement = session.get(Engagement, seeded.engagement_id)
        assert engagement is not None
        engagement.status = EngagementStatus.APPROVED
        engagement.approved_by = seeded.reviewer.user_id
        engagement.approved_at = datetime.now(UTC)
        session.commit()
        immutable = _analyze(
            client,
            seeded.engagement_id,
            workbook,
            actor=seeded.processor,
        )

    assert anonymous.status_code == 401
    assert reviewer.status_code == 403
    assert immutable.status_code == 409
    _assert_no_source_records(session)
    assert list(tmp_path.rglob("*")) == []


def test_source_analysis_hides_cross_tenant_engagements(tmp_path: Path) -> None:
    session = _session()
    tenant_a = _seed_engagement(session, label="A")
    tenant_b = _seed_engagement(session, label="B")

    with _client(session, tmp_path) as client:
        own_engagement = _analyze(
            client,
            tenant_a.engagement_id,
            _trial_balance_xlsx(),
            actor=tenant_a.processor,
        )
        response = _analyze(
            client,
            tenant_b.engagement_id,
            _trial_balance_xlsx(),
            actor=tenant_a.processor,
        )

    assert own_engagement.status_code == 200, own_engagement.text
    assert response.status_code == 404
    _assert_no_source_records(session)


def test_analysis_is_ephemeral_and_creates_no_database_or_storage_records(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        response = _analyze(
            client,
            seeded.engagement_id,
            _trial_balance_xlsx(),
            actor=seeded.processor,
        )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["analysis_token"]
    assert payload["analysis"]["raw_file_retained"] is False
    assert payload["analysis"]["purpose"] == "CURRENT_TRIAL_BALANCE"
    assert payload["analysis"]["source_format"] == "XLSX"
    assert payload["analysis"]["tb_summary"] == {
        "credit_total": "1000",
        "debit_total": "1000",
        "difference": "0",
        "is_tallied": True,
        "ledger_count": 2,
    }
    _assert_no_source_records(session)
    assert list(tmp_path.rglob("*")) == []


def test_size_and_parser_hard_blocks_leave_no_persistence(tmp_path: Path) -> None:
    session = _session()
    seeded = _seed_engagement(session)
    settings = get_settings()
    original_limit = settings.max_upload_bytes

    with _client(session, tmp_path) as client:
        settings.max_upload_bytes = 8
        oversized = _analyze(
            client,
            seeded.engagement_id,
            _trial_balance_xlsx(),
            actor=seeded.processor,
        )
        settings.max_upload_bytes = original_limit
        malformed = _analyze(
            client,
            seeded.engagement_id,
            b"not an OOXML workbook",
            actor=seeded.processor,
        )

    settings.max_upload_bytes = original_limit
    assert oversized.status_code == 413
    assert malformed.status_code == 422
    _assert_no_source_records(session)
    assert list(tmp_path.rglob("*")) == []


def test_parser_timeout_returns_safely_without_persistence(monkeypatch, tmp_path: Path) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    def slow_analysis(*args, **kwargs):
        time.sleep(0.05)
        raise AssertionError("timed-out parser result must not be used")

    monkeypatch.setattr(source_analysis_api, "analyze_source", slow_analysis)
    monkeypatch.setattr(
        source_analysis_api,
        "get_settings",
        lambda: SimpleNamespace(max_pdf_pages=200, source_analysis_timeout_seconds=0.001),
    )

    with _client(session, tmp_path) as client:
        response = _analyze(
            client,
            seeded.engagement_id,
            _trial_balance_xlsx(),
            actor=seeded.processor,
        )

    assert response.status_code == 408
    _assert_no_source_records(session)
    assert list(tmp_path.rglob("*")) == []


def test_current_trial_balance_commit_persists_only_metadata_and_normalized_ledgers(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        analysis_response = _analyze(
            client,
            seeded.engagement_id,
            _trial_balance_xlsx(),
            actor=seeded.processor,
        )
        assert analysis_response.status_code == 200, analysis_response.text
        analysis = analysis_response.json()
        commit = _commit(
            client,
            seeded.engagement_id,
            seeded.processor,
            analysis,
            declaration=(
                "I confirm this final trial balance is for 1 April 2025 to "
                "31 March 2026 and all year-end entries are posted."
            ),
        )

    assert commit.status_code == 200, commit.text
    ingestion = session.scalar(select(RawIngestion))
    assert ingestion is not None
    assert ingestion.tenant_id == seeded.tenant_id
    assert ingestion.engagement_id == seeded.engagement_id
    assert ingestion.source_purpose == "CURRENT_TRIAL_BALANCE"
    assert ingestion.source_format == "XLSX"
    assert ingestion.file_name is None
    assert ingestion.object_key is None
    assert ingestion.sha256_hex is None
    assert ingestion.byte_size is None
    assert ingestion.raw_purged_at is not None
    assert ingestion.confirmed_by == seeded.processor.user_id
    assert ingestion.normalized_sha256_hex is not None
    assert len(ingestion.normalized_sha256_hex) == 64
    assert session.scalars(select(RawIngestionSourceFile)).all() == []
    assert session.scalars(select(IngestionProcessingJob)).all() == []
    assert session.scalars(select(ComparativeSourceVersion)).all() == []
    ledgers = session.scalars(select(NormalizedLedger).order_by(NormalizedLedger.ledger_name)).all()
    assert [(row.ledger_name, row.closing_balance) for row in ledgers] == [
        ("Capital Account", Decimal("1000.00")),
        ("Cash-in-Hand", Decimal("-1000.00")),
    ]
    assert list(tmp_path.rglob("*")) == []


def test_current_trial_balance_commit_preserves_decimal_amounts_beyond_float_precision(
    monkeypatch,
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)
    exact_amount = Decimal("9007199254740993.27")
    captured_result = None

    def exact_analysis(_content: bytes, **kwargs) -> SourceAnalysis:
        return SourceAnalysis(
            purpose=SourcePurpose.CURRENT_TRIAL_BALANCE,
            source_format=SourceFormat.XLSX,
            ledgers=(
                CandidateLedger("Exact debit", -exact_amount),
                CandidateLedger("Exact credit", exact_amount),
            ),
            selected_period=ReportingPeriod(date(2025, 4, 1), date(2026, 3, 31)),
            context_fingerprint=kwargs["context"].fingerprint(),
        )

    monkeypatch.setattr(source_analysis_api, "analyze_source", exact_analysis)

    def capture_exact_ledgers(*_args, result, **_kwargs):
        nonlocal captured_result
        captured_result = result
        return []

    monkeypatch.setattr(
        source_analysis_application,
        "persist_normalized_ledgers",
        capture_exact_ledgers,
    )
    with _client(session, tmp_path) as client:
        analyzed = _analyze(
            client,
            seeded.engagement_id,
            b"sanitized workbook bytes",
            actor=seeded.processor,
        )
        assert analyzed.status_code == 200, analyzed.text
        assert analyzed.json()["analysis"]["ledgers"][0]["closing_balance"] == str(-exact_amount)
        committed = _commit(
            client,
            seeded.engagement_id,
            seeded.processor,
            analyzed.json(),
            declaration=_current_declaration(),
        )

    assert committed.status_code == 200, committed.text
    assert captured_result is not None
    assert sorted(row.closing_balance for row in captured_result.ledgers) == [
        -exact_amount,
        exact_amount,
    ]


def test_current_trial_balance_commit_recomputes_balance_instead_of_trusting_issue_metadata(
    monkeypatch,
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    def inconsistent_analysis(_content: bytes, **kwargs) -> SourceAnalysis:
        return SourceAnalysis(
            purpose=SourcePurpose.CURRENT_TRIAL_BALANCE,
            source_format=SourceFormat.XLSX,
            ledgers=(
                CandidateLedger("Debit", Decimal("-100")),
                CandidateLedger("Credit", Decimal("99")),
            ),
            issues=(),
            selected_period=ReportingPeriod(date(2025, 4, 1), date(2026, 3, 31)),
            context_fingerprint=kwargs["context"].fingerprint(),
        )

    monkeypatch.setattr(source_analysis_api, "analyze_source", inconsistent_analysis)
    with _client(session, tmp_path) as client:
        analyzed = _analyze(
            client,
            seeded.engagement_id,
            b"sanitized workbook bytes",
            actor=seeded.processor,
        )
        assert analyzed.status_code == 200, analyzed.text
        assert analyzed.json()["analysis"]["issues"] == []
        assert analyzed.json()["analysis"]["tb_summary"]["is_tallied"] is False
        committed = _commit(
            client,
            seeded.engagement_id,
            seeded.processor,
            analyzed.json(),
            declaration=_current_declaration(),
        )

    assert committed.status_code == 422
    assert committed.json()["detail"]["code"] == "ANALYSIS_HAS_HARD_BLOCKS"
    _assert_no_source_records(session)


def test_analysis_token_rejects_tampering_cross_engagement_binding_and_replay(
    tmp_path: Path,
) -> None:
    session = _session()
    first = _seed_engagement(session, label="First")
    second = _seed_engagement(session, label="Second", tenant_id=first.tenant_id)
    second_engagement = session.get(Engagement, second.engagement_id)
    assert second_engagement is not None
    second_engagement.assigned_processor_id = first.processor.user_id
    session.commit()

    with _client(session, tmp_path) as client:
        analysis_response = _analyze(
            client,
            first.engagement_id,
            _trial_balance_xlsx(),
            actor=first.processor,
        )
        assert analysis_response.status_code == 200, analysis_response.text
        analysis = analysis_response.json()
        token = analysis["analysis_token"]
        tampered_analysis = dict(analysis)
        tampered_analysis["analysis_token"] = token[:-1] + ("0" if token[-1] != "0" else "1")

        tampered = _commit(
            client,
            first.engagement_id,
            first.processor,
            tampered_analysis,
            declaration=_current_declaration(),
        )
        cross_engagement = _commit(
            client,
            second.engagement_id,
            first.processor,
            analysis,
            declaration=_current_declaration(),
        )
        accepted = _commit(
            client,
            first.engagement_id,
            first.processor,
            analysis,
            declaration=_current_declaration(),
        )
        replay = _commit(
            client,
            first.engagement_id,
            first.processor,
            analysis,
            declaration=_current_declaration(),
        )

    assert tampered.status_code == 422
    assert cross_engagement.status_code == 422
    assert accepted.status_code == 200, accepted.text
    assert replay.status_code == 409
    ingestions = session.scalars(select(RawIngestion)).all()
    assert len(ingestions) == 1
    assert ingestions[0].engagement_id == first.engagement_id


def test_analysis_commit_rejects_changed_engagement_context(tmp_path: Path) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        response = _analyze(
            client,
            seeded.engagement_id,
            _trial_balance_xlsx(),
            actor=seeded.processor,
        )
        assert response.status_code == 200, response.text
        engagement = session.get(Engagement, seeded.engagement_id)
        assert engagement is not None
        entity = session.get(ClientEntity, engagement.entity_id)
        assert entity is not None
        entity.name = "Renamed after analysis"
        session.commit()

        committed = _commit(
            client,
            seeded.engagement_id,
            seeded.processor,
            response.json(),
            declaration=_current_declaration(),
        )

    assert committed.status_code == 422
    assert committed.json()["detail"]["code"] == "STALE_ANALYSIS_CONTEXT"
    _assert_no_source_records(session)


def test_current_trial_balance_commit_requires_exact_period_declaration(
    tmp_path: Path,
) -> None:
    session = _session()
    seeded = _seed_engagement(session)

    with _client(session, tmp_path) as client:
        response = _analyze(
            client,
            seeded.engagement_id,
            _trial_balance_xlsx(),
            actor=seeded.processor,
        )
        assert response.status_code == 200, response.text
        rejected = _commit(
            client,
            seeded.engagement_id,
            seeded.processor,
            response.json(),
            declaration="I confirm the balances are correct.",
        )

    assert rejected.status_code == 422
    _assert_no_source_records(session)


def _analyze(
    client: TestClient,
    engagement_id: UUID,
    content: bytes,
    *,
    actor: User | None = None,
):
    headers = {"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
    if actor is not None:
        headers["Authorization"] = f"Bearer {create_access_token(actor)}"
    return client.post(
        f"/engine/engagements/{engagement_id}/source-analysis",
        params={
            "preprocessing_acknowledged": "true",
            "purpose": "CURRENT_TRIAL_BALANCE",
            "source_format": "XLSX",
        },
        content=content,
        headers=headers,
    )


def _commit(
    client: TestClient,
    engagement_id: UUID,
    actor: User,
    analysis_response: dict,
    *,
    declaration: str,
):
    return client.post(
        f"/engine/engagements/{engagement_id}/source-analysis/commit",
        headers={"Authorization": f"Bearer {create_access_token(actor)}"},
        json={
            "analysis_token": analysis_response["analysis_token"],
            "declaration": declaration,
            "ledger_decisions": [
                {"row_id": row["row_id"], "accepted": True, "reason": None}
                for row in analysis_response["analysis"]["ledgers"]
            ],
            "fact_decisions": [],
        },
    )


def _current_declaration() -> str:
    return (
        "I confirm this final trial balance is for 1 April 2025 to "
        "31 March 2026 and all year-end entries are posted."
    )


def _trial_balance_xlsx() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Trial Balance"
    sheet.append(["For the year ended 31 March 2026"])
    sheet.append(["Ledger Name", "Parent Group", "Debit", "Credit"])
    sheet.append(["Cash-in-Hand", "Cash-in-Hand", 1000, None])
    sheet.append(["Capital Account", "Capital Account", None, 1000])
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def _seed_engagement(
    session: Session,
    *,
    label: str = "API",
    tenant_id: UUID | None = None,
) -> SeededEngagement:
    actual_tenant_id = tenant_id or uuid4()
    if session.get(Tenant, actual_tenant_id) is None:
        session.add(Tenant(tenant_id=actual_tenant_id, firm_name=f"{label} Test Firm"))
    processor = User(
        user_id=uuid4(),
        tenant_id=actual_tenant_id,
        email=f"processor-{uuid4().hex[:8]}@example.test",
        name=f"{label} Processor",
        role=UserRole.PROCESSOR,
    )
    reviewer = User(
        user_id=uuid4(),
        tenant_id=actual_tenant_id,
        email=f"reviewer-{uuid4().hex[:8]}@example.test",
        name=f"{label} Reviewer",
        role=UserRole.REVIEWER,
    )
    entity_id = uuid4()
    engagement_id = uuid4()
    session.add_all(
        [
            processor,
            reviewer,
            ClientEntity(
                entity_id=entity_id,
                tenant_id=actual_tenant_id,
                name=f"M/s {label} Test Traders",
                constitution="PROPRIETORSHIP",
                pan="ABCDE1234F",
            ),
            Engagement(
                engagement_id=engagement_id,
                tenant_id=actual_tenant_id,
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
    return SeededEngagement(actual_tenant_id, engagement_id, processor, reviewer)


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


def _assert_no_source_records(session: Session) -> None:
    assert session.scalars(select(RawIngestion)).all() == []
    assert session.scalars(select(RawIngestionSourceFile)).all() == []
    assert session.scalars(select(IngestionProcessingJob)).all() == []
    assert session.scalars(select(NormalizedLedger)).all() == []
    assert session.scalars(select(ComparativeSourceVersion)).all() == []


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()
