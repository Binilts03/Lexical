from datetime import date
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.application.ingestion import InMemoryObjectStorage, receive_raw_ingestion
from app.persistence.models import (
    Base,
    ClientEntity,
    Engagement,
    IngestionStatus,
    RawIngestion,
    SourceChannel,
    Tenant,
    User,
)


def test_receive_raw_ingestion_stores_raw_artifact_metadata_and_tenant_lineage() -> None:
    session = _session()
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
    storage = InMemoryObjectStorage()

    ingestion = receive_raw_ingestion(
        session,
        storage=storage,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        imported_by=user_id,
        source_channel=SourceChannel.TALLY_XML,
        filename="ledger-master.xml",
        content=b"<ENVELOPE><LEDGER>Cash</LEDGER></ENVELOPE>",
    )

    persisted = session.scalar(
        select(RawIngestion).where(RawIngestion.ingestion_id == ingestion.ingestion_id)
    )
    assert persisted is not None
    assert persisted.tenant_id == tenant_id
    assert persisted.engagement_id == engagement_id
    assert persisted.source_channel == SourceChannel.TALLY_XML
    assert persisted.status == IngestionStatus.RECEIVED
    assert persisted.file_name == "ledger-master.xml"
    assert persisted.byte_size == 42
    assert (
        persisted.sha256_hex
        == "223055fbf6dcd6f5a3cafa52e4c0e1dc264c2213b6ac0df1cdb79ced70f5855d"
    )
    assert persisted.object_key in storage.objects
    assert storage.objects[persisted.object_key] == b"<ENVELOPE><LEDGER>Cash</LEDGER></ENVELOPE>"


def test_receive_raw_ingestion_rejects_cross_tenant_engagement() -> None:
    session = _session()
    tenant_id = uuid4()
    other_tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    engagement_id = uuid4()
    session.add(Tenant(tenant_id=tenant_id, firm_name="NCE Test Firm"))
    session.add(Tenant(tenant_id=other_tenant_id, firm_name="Other Firm"))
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
            tenant_id=other_tenant_id,
            name="Other Entity",
            constitution="PROPRIETORSHIP",
        )
    )
    session.add(
        Engagement(
            engagement_id=engagement_id,
            tenant_id=other_tenant_id,
            entity_id=entity_id,
            period_start=date(2025, 4, 1),
            period_end=date(2026, 3, 31),
            created_by=user_id,
        )
    )
    session.commit()

    try:
        receive_raw_ingestion(
            session,
            storage=InMemoryObjectStorage(),
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            imported_by=user_id,
            source_channel=SourceChannel.EXCEL,
            filename="trial-balance.xlsx",
            content=b"xlsx bytes",
        )
    except ValueError as exc:
        assert str(exc) == "Engagement does not belong to tenant."
    else:
        raise AssertionError("Expected cross-tenant ingestion to be rejected.")


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()
