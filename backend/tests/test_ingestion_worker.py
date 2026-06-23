from unittest.mock import Mock

from sqlalchemy.orm import Session

from app.workers.ingestion import run_once


def test_ingestion_worker_run_once_opens_session_and_processes_one_job() -> None:
    session = Mock(spec=Session)
    session_factory = Mock(return_value=session)
    storage = Mock()
    processor = Mock(return_value="job-1")

    result = run_once(
        session_factory=session_factory,
        storage=storage,
        processor=processor,
    )

    assert result == "job-1"
    session_factory.assert_called_once_with()
    processor.assert_called_once_with(session, storage=storage)
    session.close.assert_called_once_with()
