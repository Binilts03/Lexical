from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.application.connected_imports import persist_connected_zoho_import
from app.application.engagement_state import build_engagement_state
from app.application.ingestion import InMemoryObjectStorage
from app.domain.imports.zoho import pull_zoho_import
from app.persistence.models import (
    Base,
    BillOutstandingRecord,
    ClientEntity,
    Engagement,
    NormalizedLedger,
    RawIngestion,
    RawIngestionSourceFile,
    SourceChannel,
    Tenant,
    User,
    ZohoAssetReferenceRecord,
)


def test_connected_zoho_import_persists_source_manifest_and_canonical_state() -> None:
    session = _session()
    tenant_id, user_id, engagement_id = _seed_engagement(session)
    storage = InMemoryObjectStorage()
    result = pull_zoho_import(
        StaticZohoDataClient(),
        organization_id="org-1",
        period_start=date(2025, 4, 1),
        period_end=date(2026, 3, 31),
    )

    ingestion = persist_connected_zoho_import(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        imported_by=user_id,
        organization_id="org-1",
        result=result,
        source_payload={
            "organization_id": "org-1",
            "source": "Zoho Books connected API",
        },
    )

    assert ingestion.source_channel == SourceChannel.ZOHO_API
    assert session.scalars(select(RawIngestion)).one().status == "VALIDATED"
    source_file = session.scalars(select(RawIngestionSourceFile)).one()
    assert source_file.file_role == "ZOHO_JSON"
    assert source_file.is_primary is True
    assert source_file.object_key in storage.objects
    assert session.scalars(select(NormalizedLedger)).all()[0].ledger_name == "Cash"
    bills = session.scalars(select(BillOutstandingRecord)).all()
    assert {bill.party_name for bill in bills} == {"Alpha Customer", "Beta Supplier"}
    assets = session.scalars(select(ZohoAssetReferenceRecord)).all()
    assert assets[0].asset_name == "Laptop"

    state = build_engagement_state(session, tenant_id=tenant_id, engagement_id=engagement_id)
    assert state["source_data"]["import_log"][0]["format"] == "ZOHO_API"
    assert state["source_data"]["import_log"][0]["source_files"][0]["file_role"] == "ZOHO_JSON"
    assert state["source_data"]["trade_receivables_billwise"][0]["source_channel"] == "ZOHO_API"
    assert state["source_data"]["trade_payables_billwise"][0]["is_msme"] is True
    assert state["source_data"]["zoho_asset_references"] == [
        {
            "asset_name": "Laptop",
            "asset_number": "FA-1",
            "purchase_price": 100000.0,
            "current_value": 60000.0,
            "purchase_date": None,
            "depreciation_type": None,
            "asset_account_id": None,
        }
    ]


class StaticZohoDataClient:
    def paginate(
        self,
        path: str,
        _collection_key: str,
        _params: dict[str, str | int],
    ) -> list[dict[str, object]]:
        if path == "/chartofaccounts":
            return [
                {
                    "account_id": "cash",
                    "account_name": "Cash",
                    "account_type": "cash",
                    "parent_account_name": "Cash and bank",
                    "current_balance": 5000,
                    "is_active": True,
                },
                {
                    "account_id": "capital",
                    "account_name": "Capital",
                    "account_type": "equity",
                    "current_balance": 5000,
                    "is_active": True,
                },
            ]
        if path == "/invoices":
            return [
                {
                    "customer_name": "Alpha Customer",
                    "invoice_number": "INV-1",
                    "date": "2025-09-01",
                    "due_date": "2025-10-01",
                    "balance": 1500,
                }
            ]
        if path == "/bills":
            return [
                {
                    "vendor_name": "Beta Supplier",
                    "vendor_id": "vendor-1",
                    "bill_number": "BILL-1",
                    "date": "2025-01-01",
                    "due_date": "2025-01-31",
                    "balance": 2000,
                }
            ]
        if path == "/contacts":
            return [
                {
                    "contact_id": "vendor-1",
                    "custom_fields": [{"label": "MSME Registration", "value": "Yes"}],
                }
            ]
        if path == "/fixedassets":
            return [
                {
                    "asset_name": "Laptop",
                    "asset_number": "FA-1",
                    "purchase_price": 100000,
                    "current_value": 60000,
                }
            ]
        return []

    def get(self, _path: str, _params: dict[str, str | int]) -> dict[str, object]:
        return {}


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
