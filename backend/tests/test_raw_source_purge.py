from datetime import date
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.application.ingestion import InMemoryObjectStorage
from app.maintenance.purge_raw_sources import purge_legacy_raw_sources
from app.persistence.models import (
    Base,
    ClientEntity,
    Engagement,
    IngestionStatus,
    RawIngestion,
    RawIngestionSourceFile,
    SourceChannel,
    Tenant,
    User,
    UserRole,
)


def test_raw_source_purge_is_dry_run_first_and_never_targets_other_tenants() -> None:
    session = sessionmaker(bind=create_engine("sqlite+pysqlite:///:memory:"))()
    Base.metadata.create_all(session.bind)
    storage = InMemoryObjectStorage()
    tenant_id, engagement_id, user_id = _seed(session, "target")
    other_tenant_id, other_engagement_id, other_user_id = _seed(session, "other")
    target = _raw_ingestion(session, tenant_id, engagement_id, user_id, "target.xml")
    other = _raw_ingestion(
        session,
        other_tenant_id,
        other_engagement_id,
        other_user_id,
        "other.xml",
    )
    storage.put_bytes(target.object_key, b"target-private-source")
    storage.put_bytes(other.object_key, b"other-private-source")

    preview = purge_legacy_raw_sources(session, storage, tenant_id=tenant_id)
    assert preview.dry_run is True
    assert preview.object_count == 1
    assert target.object_key in storage.objects

    receipt = purge_legacy_raw_sources(
        session,
        storage,
        tenant_id=tenant_id,
        dry_run=False,
    )
    session.refresh(target)
    assert receipt.dry_run is False
    assert target.object_key is None
    assert target.file_name is None
    assert target.sha256_hex is None
    assert target.raw_purged_at is not None
    assert (
        session.scalars(
            select(RawIngestionSourceFile).where(
                RawIngestionSourceFile.ingestion_id == target.ingestion_id
            )
        ).all()
        == []
    )
    assert other.object_key in storage.objects
    assert session.get(RawIngestion, other.ingestion_id).object_key == other.object_key


def _seed(session, label: str):
    tenant_id, entity_id, user_id, engagement_id = uuid4(), uuid4(), uuid4(), uuid4()
    session.add_all(
        [
            Tenant(tenant_id=tenant_id, firm_name=f"{label} firm"),
            User(
                user_id=user_id,
                tenant_id=tenant_id,
                email=f"{label}@example.test",
                name=label,
                role=UserRole.PROCESSOR,
            ),
            ClientEntity(
                entity_id=entity_id,
                tenant_id=tenant_id,
                name=f"{label} entity",
                constitution="PROPRIETORSHIP",
            ),
            Engagement(
                engagement_id=engagement_id,
                tenant_id=tenant_id,
                entity_id=entity_id,
                period_start=date(2025, 4, 1),
                period_end=date(2026, 3, 31),
                created_by=user_id,
                assigned_processor_id=user_id,
            ),
        ]
    )
    session.commit()
    return tenant_id, engagement_id, user_id


def _raw_ingestion(session, tenant_id, engagement_id, user_id, file_name):
    ingestion_id = uuid4()
    object_key = f"tenants/{tenant_id}/engagements/{engagement_id}/{file_name}"
    ingestion = RawIngestion(
        ingestion_id=ingestion_id,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        source_channel=SourceChannel.TALLY_XML,
        status=IngestionStatus.VALIDATED,
        file_name=file_name,
        object_key=object_key,
        sha256_hex="a" * 64,
        byte_size=42,
        imported_by=user_id,
    )
    session.add(ingestion)
    session.flush()
    session.add(
        RawIngestionSourceFile(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            file_role="TRIAL_BALANCE",
            file_name=file_name,
            object_key=object_key,
            sha256_hex="a" * 64,
            byte_size=42,
            is_primary=True,
        )
    )
    session.commit()
    return ingestion
