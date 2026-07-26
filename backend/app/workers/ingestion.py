from __future__ import annotations

import logging
import time
from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker

from app.application.ingestion import ObjectStorage
from app.application.ingestion_processing_jobs import run_next_processing_job
from app.application.storage import build_object_storage
from app.persistence.models import IngestionProcessingJob
from app.persistence.session import get_session_factory

logger = logging.getLogger(__name__)

Processor = Callable[..., IngestionProcessingJob | None]


def run_once(
    *,
    session_factory: sessionmaker[Session],
    storage: ObjectStorage,
    processor: Processor = run_next_processing_job,
) -> IngestionProcessingJob | None:
    session = session_factory()
    try:
        return processor(session, storage=storage)
    finally:
        session.close()


def run_forever(
    *,
    poll_interval_seconds: float = 2.0,
    session_factory: sessionmaker[Session] | None = None,
    storage: ObjectStorage | None = None,
) -> None:
    resolved_session_factory = session_factory or get_session_factory()
    resolved_storage = storage or build_object_storage()
    while True:
        try:
            job = run_once(
                session_factory=resolved_session_factory,
                storage=resolved_storage,
            )
        except Exception:
            logger.exception(
                "Ingestion worker iteration failed; retrying in %.1f seconds",
                poll_interval_seconds,
            )
            time.sleep(poll_interval_seconds)
            continue
        if job is None:
            time.sleep(poll_interval_seconds)
        else:
            logger.info("Processed ingestion job %s with status %s", job.job_id, job.status)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run_forever()


if __name__ == "__main__":
    main()
