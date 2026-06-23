from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.application.ingestion import InMemoryObjectStorage
from app.application.ingestion_processing_jobs import (
    enqueue_ingestion_processing,
    run_next_processing_job,
)
from app.persistence.models import (
    Base,
    ClientEntity,
    Engagement,
    IngestionProcessingJob,
    IngestionProcessingJobStatus,
    IngestionStatus,
    NormalizedLedger,
    RawIngestion,
    SourceChannel,
    Tenant,
    User,
)


def test_enqueue_ingestion_processing_creates_queued_job_without_parsing() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_raw_ingestion(session)

    job = enqueue_ingestion_processing(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
    )

    ingestion = session.get(RawIngestion, ingestion_id)
    persisted_job = session.get(IngestionProcessingJob, job.job_id)
    assert ingestion is not None
    assert ingestion.status == IngestionStatus.RECEIVED
    assert persisted_job is not None
    assert persisted_job.status == IngestionProcessingJobStatus.QUEUED
    assert persisted_job.ingestion_id == ingestion_id
    assert persisted_job.tenant_id == tenant_id
    assert persisted_job.engagement_id == engagement_id
    assert persisted_job.attempts == 0


def test_run_next_processing_job_claims_queue_and_marks_success() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_raw_ingestion(session)
    storage = InMemoryObjectStorage()
    storage.put_bytes(
        "raw/trial-balance.csv",
        (
            b"Ledger Name,Parent Group,Debit,Credit\n"
            b"Cash,Cash-in-Hand,1000,\n"
            b"Capital,Capital Account,,1000\n"
        ),
    )
    job = enqueue_ingestion_processing(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
    )

    processed_job = run_next_processing_job(session, storage=storage)

    ledgers = session.scalars(select(NormalizedLedger)).all()
    ingestion = session.get(RawIngestion, ingestion_id)
    assert processed_job is not None
    assert processed_job.job_id == job.job_id
    assert processed_job.status == IngestionProcessingJobStatus.SUCCEEDED
    assert processed_job.attempts == 1
    assert processed_job.started_at is not None
    assert processed_job.finished_at is not None
    assert processed_job.last_error is None
    assert ingestion is not None
    assert ingestion.status == IngestionStatus.VALIDATED
    assert sorted(row.ledger_name for row in ledgers) == ["Capital", "Cash"]


def test_run_next_processing_job_marks_job_and_ingestion_failed_on_storage_error() -> None:
    session = _session()
    tenant_id, _user_id, engagement_id, ingestion_id = _seed_raw_ingestion(session)
    storage = InMemoryObjectStorage()
    job = enqueue_ingestion_processing(
        session,
        tenant_id=tenant_id,
        engagement_id=engagement_id,
        ingestion_id=ingestion_id,
    )

    processed_job = run_next_processing_job(session, storage=storage)

    ingestion = session.get(RawIngestion, ingestion_id)
    assert processed_job is not None
    assert processed_job.job_id == job.job_id
    assert processed_job.status == IngestionProcessingJobStatus.FAILED
    assert processed_job.attempts == 1
    assert processed_job.finished_at is not None
    assert processed_job.last_error is not None
    assert "raw/trial-balance.csv" in processed_job.last_error
    assert ingestion is not None
    assert ingestion.status == IngestionStatus.FAILED


def _seed_raw_ingestion(session: Session) -> tuple[UUID, UUID, UUID, UUID]:
    tenant_id = uuid4()
    user_id = uuid4()
    entity_id = uuid4()
    engagement_id = uuid4()
    ingestion_id = uuid4()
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
    session.add(
        RawIngestion(
            ingestion_id=ingestion_id,
            tenant_id=tenant_id,
            engagement_id=engagement_id,
            source_channel=SourceChannel.CSV,
            status=IngestionStatus.RECEIVED,
            file_name="trial-balance.csv",
            object_key="raw/trial-balance.csv",
            sha256_hex="0" * 64,
            byte_size=128,
            imported_by=user_id,
        )
    )
    session.commit()
    return tenant_id, user_id, engagement_id, ingestion_id


def _session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()
