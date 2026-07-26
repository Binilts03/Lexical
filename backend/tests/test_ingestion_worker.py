from unittest.mock import Mock, patch

import pytest
from sqlalchemy.orm import Session

from app.workers.ingestion import run_forever, run_once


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


def test_run_forever_logs_and_continues_after_iteration_failure() -> None:
    session_factory = Mock(side_effect=[RuntimeError("db blip"), KeyboardInterrupt])

    with (
        patch("app.workers.ingestion.time.sleep") as sleep,
        pytest.raises(KeyboardInterrupt),
    ):
        run_forever(
            poll_interval_seconds=0.01,
            session_factory=session_factory,
            storage=Mock(),
        )

    # The first failure was swallowed and the loop continued to a second
    # iteration, which surfaced the KeyboardInterrupt escape hatch.
    assert session_factory.call_count == 2
    sleep.assert_called_once_with(0.01)
