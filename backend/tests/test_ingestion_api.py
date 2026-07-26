from collections.abc import Iterator
from datetime import date
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.auth import create_access_token
from app.api.ingestions import get_object_storage
from app.application.ingestion import InMemoryObjectStorage
from app.core.config import get_settings
from app.main import app
from app.persistence.models import (
    Base,
    ClientEntity,
    Engagement,
    ImportIssueRecord,
    IngestionStatus,
    LedgerClassification,
    RawIngestion,
    RawIngestionSourceFile,
    SourceChannel,
    Tenant,
    User,
)
from app.persistence.session import get_session


def test_ingestion_api_receives_upload_and_returns_lineage_metadata() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            "/engine/ingestions",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
                "source_channel": "EXCEL",
            },
            files={"file": ("trial-balance.xlsx", b"workbook bytes")},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    payload = response.json()
    assert UUID(payload["ingestion_id"])
    assert payload["tenant_id"] == str(tenant_id)
    assert payload["engagement_id"] == str(engagement_id)
    assert payload["source_channel"] == "EXCEL"
    assert payload["status"] == "RECEIVED"
    assert payload["file_name"] == "trial-balance.xlsx"
    assert payload["byte_size"] == 14
    assert (
        payload["sha256_hex"] == "92860184f82a31ed8824ef2f06029d344c6e806f6d8922bbbbd6feca4a01551e"
    )
    assert payload["object_key"] in storage.objects


def test_ingestion_api_receives_multi_file_tally_package_with_source_file_lineage() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            "/engine/ingestions/tally-package",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
            },
            files={
                "ledger_master": ("ledger-master.xml", b"<ENVELOPE><LEDGER /></ENVELOPE>"),
                "bills_receivable": ("bills-receivable.xml", b"<ENVELOPE><BILL /></ENVELOPE>"),
                "bills_payable": ("bills-payable.xml", b"<ENVELOPE><BILL /></ENVELOPE>"),
                "stock_summary": ("stock-summary.xml", b"<ENVELOPE><STOCKITEM /></ENVELOPE>"),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    payload = response.json()
    assert payload["source_channel"] == "TALLY_XML"
    assert payload["file_name"] == "ledger-master.xml"
    source_files = sorted(payload["source_files"], key=lambda row: row["file_role"])
    assert [row["file_role"] for row in source_files] == [
        "BILLS_PAYABLE",
        "BILLS_RECEIVABLE",
        "LEDGER_MASTER",
        "STOCK_SUMMARY",
    ]
    assert source_files[2]["is_primary"] is True
    assert all(row["sha256_hex"] for row in source_files)
    assert all(row["object_key"] in storage.objects for row in source_files)
    persisted_files = session.scalars(select(RawIngestionSourceFile)).all()
    assert len(persisted_files) == 4


def test_ingestion_api_processes_trial_balance_xml_as_primary_tally_package_file() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()
    trial_balance_xml = b"""
    <ENVELOPE>
      <DSPACCNAME><DSPDISPNAME>Capital Account</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA></DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA>100.00</DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Cash-in-Hand</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA>-100.00</DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
    </ENVELOPE>
    """

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        client = TestClient(app)
        upload_response = client.post(
            "/engine/ingestions/tally-package",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
            },
            files={"trial_balance": ("trial-balance.xml", trial_balance_xml)},
        )
        ingestion_id = upload_response.json()["ingestion_id"]

        process_response = client.post(
            f"/engine/ingestions/{ingestion_id}/process",
            headers={"X-User-Id": str(user_id)},
            data={"tenant_id": str(tenant_id), "engagement_id": str(engagement_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert upload_response.status_code == 201
    payload = upload_response.json()
    assert payload["source_channel"] == "TALLY_XML"
    assert payload["file_name"] == "trial-balance.xml"
    assert payload["source_files"][0]["file_role"] == "TRIAL_BALANCE"
    assert payload["source_files"][0]["is_primary"] is True
    assert process_response.status_code == 200
    processed = process_response.json()
    assert processed["status"] == "VALIDATED"
    assert [row["ledger_name"] for row in processed["ledgers"]] == [
        "Capital Account",
        "Cash-in-Hand",
    ]
    issue = session.scalar(select(ImportIssueRecord))
    assert issue is not None
    assert issue.code == "TALLY_TRIAL_BALANCE_OPENING_BALANCES_REQUIRED"


def test_ingestion_api_process_creates_classifications_for_trial_balance_xml() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()
    trial_balance_xml = b"""
    <ENVELOPE>
      <DSPACCNAME><DSPDISPNAME>Fixed Assets</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA>100.00</DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Computer</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA>100.00</DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Capital Account</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA></DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA>100.00</DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
    </ENVELOPE>
    """

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        client = TestClient(app)
        upload_response = client.post(
            "/engine/ingestions/tally-package",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
            },
            files={"trial_balance": ("trial-balance.xml", trial_balance_xml)},
        )
        ingestion_id = upload_response.json()["ingestion_id"]

        process_response = client.post(
            f"/engine/ingestions/{ingestion_id}/process",
            headers={"X-User-Id": str(user_id)},
            data={"tenant_id": str(tenant_id), "engagement_id": str(engagement_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert upload_response.status_code == 201
    assert process_response.status_code == 200
    classifications = session.scalars(
        select(LedgerClassification).order_by(LedgerClassification.ledger_name)
    ).all()
    assert [(row.ledger_name, row.icai_note) for row in classifications] == [
        ("Capital Account", "NOTE_3A_CAPITAL"),
        ("Computer", "NOTE_11_PPE"),
    ]


def test_ingestion_api_persists_rejected_tally_processing_issue() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()
    trial_balance_xml = b"""
    <ENVELOPE>
      <DSPACCNAME><DSPDISPNAME>Capital Account</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA></DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA>100.00</DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
      <DSPACCNAME><DSPDISPNAME>Cash</DSPDISPNAME></DSPACCNAME>
      <DSPACCINFO>
        <DSPCLDRAMT><DSPCLDRAMTA>-90.00</DSPCLDRAMTA></DSPCLDRAMT>
        <DSPCLCRAMT><DSPCLCRAMTA></DSPCLCRAMTA></DSPCLCRAMT>
      </DSPACCINFO>
    </ENVELOPE>
    """

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        client = TestClient(app)
        upload_response = client.post(
            "/engine/ingestions/tally-package",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
            },
            files={"ledger_master": ("trial-balance.xml", trial_balance_xml)},
        )
        ingestion_id = upload_response.json()["ingestion_id"]

        process_response = client.post(
            f"/engine/ingestions/{ingestion_id}/process",
            headers={"X-User-Id": str(user_id)},
            data={"tenant_id": str(tenant_id), "engagement_id": str(engagement_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert upload_response.status_code == 201
    assert process_response.status_code == 422
    assert "Trial balance does not tally by 10.00" in process_response.json()["detail"]
    ingestion = session.get(RawIngestion, UUID(ingestion_id))
    assert ingestion is not None
    assert ingestion.status == IngestionStatus.REJECTED
    issue = session.scalar(select(ImportIssueRecord))
    assert issue is not None
    assert issue.code == "TRIAL_BALANCE_NOT_TALLY"
    assert issue.difference == 10


def test_ingestion_api_rejects_zoho_api_as_file_backed_upload() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            "/engine/ingestions",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
                "source_channel": "ZOHO_API",
            },
            files={"file": ("zoho.json", b"{}")},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Zoho API imports must use a connected Zoho workflow, not file upload."
    }
    assert storage.objects == {}


def test_ingestion_api_rejects_unsupported_file_extension_before_storage() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            "/engine/ingestions",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
                "source_channel": "EXCEL",
            },
            files={"file": ("trial-balance.ods", b"legacy bytes")},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "Accepted extensions" in response.json()["detail"]
    assert storage.objects == {}


def test_ingestion_api_rejects_oversized_upload_before_storage() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()
    settings = get_settings()
    previous_limit = settings.max_upload_bytes
    settings.max_upload_bytes = 8

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            "/engine/ingestions",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
                "source_channel": "CSV",
            },
            files={"file": ("trial-balance.csv", b"Ledger,Debit,Credit")},
        )
    finally:
        settings.max_upload_bytes = previous_limit
        app.dependency_overrides.clear()

    assert response.status_code == 413
    assert storage.objects == {}


def test_ingestion_api_rejects_cross_tenant_upload_with_404() -> None:
    session = _session()
    tenant_id = uuid4()
    other_tenant_id, user_id, engagement_id = _seed_engagement(session)
    session.add(Tenant(tenant_id=tenant_id, firm_name="Blocked Firm"))
    session.commit()
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            "/engine/ingestions",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
                "source_channel": "CSV",
            },
            files={"file": ("trial-balance.csv", b"Ledger,Debit,Credit")},
        )
    finally:
        app.dependency_overrides.clear()

    assert other_tenant_id != tenant_id
    assert response.status_code == 403
    assert response.json() == {"detail": "Authenticated user does not belong to tenant."}
    assert storage.objects == {}


def test_ingestion_api_rejects_upload_when_imported_by_differs_from_authenticated_user() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    other_user_id = uuid4()
    session.add(
        User(
            user_id=other_user_id,
            tenant_id=tenant_id,
            email="other@example.test",
            name="Other CA",
            role="processor",
        )
    )
    session.commit()
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            "/engine/ingestions",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(other_user_id),
                "source_channel": "CSV",
            },
            files={"file": ("trial-balance.csv", b"Ledger,Debit,Credit")},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403
    assert response.json() == {"detail": "Authenticated user must match imported_by."}
    assert storage.objects == {}


def test_ingestion_api_returns_ingestion_status() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    ingestion_id = uuid4()
    session.add(
        RawIngestion(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.CSV,
            status=IngestionStatus.RECEIVED,
            file_name="trial-balance.csv",
            object_key="raw/trial-balance.csv",
            sha256_hex="1" * 64,
            byte_size=19,
            imported_by=user_id,
        )
    )
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).get(
            f"/engine/ingestions/{ingestion_id}",
            headers={"X-User-Id": str(user_id)},
            params={"tenant_id": str(tenant_id), "engagement_id": str(engagement_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["ingestion_id"] == str(ingestion_id)
    assert payload["status"] == "RECEIVED"
    assert payload["source_channel"] == "CSV"
    assert payload["file_name"] == "trial-balance.csv"


def test_ingestion_api_rejects_unassigned_processor_status_read() -> None:
    session = _session()
    tenant_id, assigned_processor_id, engagement_id = _seed_engagement(session)
    other_processor_id = uuid4()
    session.add(
        User(
            user_id=other_processor_id,
            tenant_id=tenant_id,
            email="other-processor@example.test",
            name="Other Processor",
            role="processor",
        )
    )
    engagement = session.get(Engagement, engagement_id)
    assert engagement is not None
    engagement.assigned_processor_id = assigned_processor_id
    ingestion_id = uuid4()
    session.add(
        RawIngestion(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.CSV,
            status=IngestionStatus.RECEIVED,
            file_name="trial-balance.csv",
            object_key="raw/trial-balance.csv",
            sha256_hex="1" * 64,
            byte_size=19,
            imported_by=assigned_processor_id,
        )
    )
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).get(
            f"/engine/ingestions/{ingestion_id}",
            headers={"X-User-Id": str(other_processor_id)},
            params={"tenant_id": str(tenant_id), "engagement_id": str(engagement_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403
    assert response.json() == {
        "detail": "Only assigned engagement participants can access this engagement."
    }


def test_ingestion_api_processes_received_csv_and_returns_persisted_ledgers() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    ingestion_id = uuid4()
    session.add(
        RawIngestion(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.CSV,
            status=IngestionStatus.RECEIVED,
            file_name="trial-balance.csv",
            object_key="raw/trial-balance.csv",
            sha256_hex="1" * 64,
            byte_size=88,
            imported_by=user_id,
        )
    )
    session.commit()
    storage = InMemoryObjectStorage()
    storage.put_bytes(
        "raw/trial-balance.csv",
        (
            b"Ledger Name,Parent Group,Debit,Credit\n"
            b"Cash,Cash-in-Hand,1000,\n"
            b"Capital,Capital Account,,1000\n"
        ),
    )

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            f"/engine/ingestions/{ingestion_id}/process",
            headers={"X-User-Id": str(user_id)},
            data={"tenant_id": str(tenant_id), "engagement_id": str(engagement_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "VALIDATED"
    assert [row["ledger_name"] for row in payload["ledgers"]] == ["Cash", "Capital"]
    assert payload["ledgers"][0]["closing_balance"] == "-1000.00"
    assert payload["ledgers"][1]["closing_balance"] == "1000.00"


def test_ingestion_api_enqueues_processing_job_without_running_parser() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    ingestion_id = uuid4()
    session.add(
        RawIngestion(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.CSV,
            status=IngestionStatus.RECEIVED,
            file_name="trial-balance.csv",
            object_key="raw/missing-from-storage.csv",
            sha256_hex="1" * 64,
            byte_size=88,
            imported_by=user_id,
        )
    )
    session.commit()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    try:
        response = TestClient(app).post(
            f"/engine/ingestions/{ingestion_id}/processing-jobs",
            headers={"X-User-Id": str(user_id)},
            data={"tenant_id": str(tenant_id), "engagement_id": str(engagement_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 202
    payload = response.json()
    assert UUID(payload["job_id"])
    assert payload["ingestion_id"] == str(ingestion_id)
    assert payload["status"] == "QUEUED"


def test_ingestion_api_rejects_tally_package_without_preprocessing_acknowledgement() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            "/engine/ingestions/tally-package",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
            },
            files={"trial_balance": ("trial-balance.xml", b"<ENVELOPE />")},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "PREPROCESSING_NOTICE_NOT_ACKNOWLEDGED"
    assert detail["severity"] == "HARD_BLOCK"
    assert storage.objects == {}
    assert session.scalars(select(RawIngestion)).all() == []


def test_ingestion_api_tally_package_stores_primary_file_once() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            "/engine/ingestions/tally-package",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
            },
            files={
                "trial_balance": ("trial-balance.xml", b"<ENVELOPE><DSPACCNAME /></ENVELOPE>"),
                "bills_receivable": ("bills-receivable.xml", b"<ENVELOPE><BILL /></ENVELOPE>"),
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    payload = response.json()
    assert len(storage.objects) == 2
    assert payload["object_key"] in storage.objects
    primary_source_file = next(row for row in payload["source_files"] if row["is_primary"])
    assert primary_source_file["file_role"] == "TRIAL_BALANCE"
    assert primary_source_file["object_key"] == payload["object_key"]


def _seed_engagement(session: Session) -> tuple[UUID, UUID, UUID]:
    tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    engagement_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="NCE Test Firm"))
    session.add(
        User(
            user_id=user_id,
            tenant_id=tenant_id,
            email="ca@example.test",
            name="CA",
            role="firm_admin",
        )
    )
    session.add(
        ClientEntity(
            entity_id=entity_id,
            tenant_id=tenant_id,
            name="M/s Ram Traders",
            constitution="PROPRIETORSHIP",
        )
    )
    session.add(
        Engagement(
            engagement_id=engagement_id,
            tenant_id=tenant_id,
            entity_id=entity_id,
            period_start=date(2025, 4, 1),
            period_end=date(2026, 3, 31),
            created_by=user_id,
        )
    )
    session.commit()
    return tenant_id, user_id, engagement_id


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_ingestion_form_routes_derive_tenant_from_token_when_omitted() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        client = TestClient(app)
        created = client.post(
            "/engine/ingestions",
            headers={"X-User-Id": str(user_id)},
            data={
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
                "source_channel": "EXCEL",
            },
            files={"file": ("trial-balance.xlsx", b"workbook bytes")},
        )
        job = client.post(
            f"/engine/ingestions/{created.json()['ingestion_id']}/processing-jobs",
            headers={"X-User-Id": str(user_id)},
            data={"engagement_id": str(engagement_id)},
        )
    finally:
        app.dependency_overrides.clear()

    assert created.status_code == 201
    assert created.json()["tenant_id"] == str(tenant_id)
    assert job.status_code == 202
    assert job.json()["status"] == "QUEUED"


def test_ingestion_form_route_rejects_mismatched_tenant_id() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            "/engine/ingestions",
            headers={"X-User-Id": str(user_id)},
            data={
                "tenant_id": str(uuid4()),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
                "source_channel": "EXCEL",
            },
            files={"file": ("trial-balance.xlsx", b"workbook bytes")},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403


def test_ingestion_api_accepts_jwt_bearer_token_for_upload() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()
    user = session.get(User, user_id)
    assert user is not None

    def override_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_object_storage] = lambda: storage
    try:
        response = TestClient(app).post(
            "/engine/ingestions",
            headers={"Authorization": f"Bearer {create_access_token(user)}"},
            data={
                "tenant_id": str(tenant_id),
                "engagement_id": str(engagement_id),
                "imported_by": str(user_id),
                "preprocessing_acknowledged": "true",
                "source_channel": "EXCEL",
            },
            files={"file": ("trial-balance.xlsx", b"workbook bytes")},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    assert response.json()["status"] == "RECEIVED"
    assert response.json()["object_key"] in storage.objects
