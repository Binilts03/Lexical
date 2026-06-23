from collections.abc import Iterator

import pytest

from app.core.config import get_settings


@pytest.fixture(autouse=True)
def enable_local_header_auth_for_legacy_tests() -> Iterator[None]:
    settings = get_settings()
    previous = settings.allow_local_header_auth
    settings.allow_local_header_auth = True
    try:
        yield
    finally:
        settings.allow_local_header_auth = previous
