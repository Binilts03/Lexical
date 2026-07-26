from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application.ingestion import ObjectStorage
from app.application.ingestion_processing import process_raw_ingestion
from app.core.config import get_settings
from app.domain.exceptions import EntityNotFoundError
from app.persistence.models import (
    IngestionProcessingJob,
    IngestionProcessingJobStatus,
    RawIngestion,
)

MAX_JOB_ATTEMPTS = 3


def enqueue_ingestion_processing(
    session: Session,
    *,
    tenant_id: UUID,
    engagement_id: UUID,
    ingestion_id: UUID,
) -> IngestionProcessingJob:
    ingestion = session.scalar(
        select(RawIngestion).where(
            RawIngestion.ingestion_id == ingestion_id,
            RawIngestion.tenant_id == tenant_id,
            RawIngestion.engagement_id == engagement_id,
        )
    )
    if ingestion is None:
        raise EntityNotFoundError("Raw ingestion does not belong to tenant and engagement.")

    existing_job = session.scalar(
        select(IngestionProcessingJob)
        .where(
            IngestionProcessingJob.ingestion_id == ingestion_id,
            IngestionProcessingJob.status.in_(
                [
                    IngestionProcessingJobStatus.QUEUED,
                    IngestionProcessingJobStatus.RUNNING,
                ]
            ),
        )
        .order_by(IngestionProcessingJob.created_at)
    )
    if existing_job is not None:
        return existing_job

    job = IngestionProcessingJob(
        ingestion_id=ingestion.ingestion_id,
        tenant_id=ingestion.tenant_id,
        engagement_id=ingestion.engagement_id,
        status=IngestionProcessingJobStatus.QUEUED,
    )
    session.add(job)
    try:
        session.commit()
    except IntegrityError:
        # Another request enqueued an active job for this ingestion between the
        # check above and this insert (unique partial index on active jobs).
        session.rollback()
        raced_job = session.scalar(
            select(IngestionProcessingJob)
            .where(
                IngestionProcessingJob.ingestion_id == ingestion_id,
                IngestionProcessingJob.status.in_(
                    [
                        IngestionProcessingJobStatus.QUEUED,
                        IngestionProcessingJobStatus.RUNNING,
                    ]
                ),
            )
            .order_by(IngestionProcessingJob.created_at)
        )
        if raced_job is not None:
            return raced_job
        raise
    session.refresh(job)
    return job


def run_next_processing_job(
    session: Session,
    *,
    storage: ObjectStorage,
) -> IngestionProcessingJob | None:
    _recover_stale_running_jobs(session)
    job_query = (
        select(IngestionProcessingJob)
        .where(
            or_(
                IngestionProcessingJob.status == IngestionProcessingJobStatus.QUEUED,
                # Bounded retry: re-claim FAILED jobs until the attempt cap;
                # jobs at the cap stay FAILED for manual intervention.
                (IngestionProcessingJob.status == IngestionProcessingJobStatus.FAILED)
                & (IngestionProcessingJob.attempts < MAX_JOB_ATTEMPTS),
            )
        )
        .order_by(IngestionProcessingJob.created_at)
        .limit(1)
    )
    if session.get_bind().dialect.name != "sqlite":
        job_query = job_query.with_for_update(skip_locked=True)
    job = session.scalar(job_query)
    if job is None:
        return None

    job.status = IngestionProcessingJobStatus.RUNNING
    job.attempts += 1
    job.started_at = _now()
    job.finished_at = None
    job.last_error = None
    session.commit()

    try:
        process_raw_ingestion(
            session,
            storage=storage,
            tenant_id=job.tenant_id,
            engagement_id=job.engagement_id,
            ingestion_id=job.ingestion_id,
        )
    except Exception as exc:
        job.status = IngestionProcessingJobStatus.FAILED
        job.last_error = str(exc)
        job.finished_at = _now()
        session.commit()
        return job

    job.status = IngestionProcessingJobStatus.SUCCEEDED
    job.finished_at = _now()
    session.commit()
    return job


def _now() -> datetime:
    return datetime.now(UTC)


def _recover_stale_running_jobs(session: Session) -> None:
    timeout = timedelta(minutes=get_settings().ingestion_job_stale_minutes)
    cutoff = _now() - timeout
    stale_jobs = list(
        session.scalars(
            select(IngestionProcessingJob).where(
                IngestionProcessingJob.status == IngestionProcessingJobStatus.RUNNING,
                IngestionProcessingJob.started_at.is_not(None),
                IngestionProcessingJob.started_at < cutoff,
            )
        )
    )
    if not stale_jobs:
        return
    for job in stale_jobs:
        job.status = IngestionProcessingJobStatus.QUEUED
        job.last_error = "Recovered stale RUNNING processing job."
        job.started_at = None
        job.finished_at = None
    session.commit()
