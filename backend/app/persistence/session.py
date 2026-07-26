from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    url = _sqlalchemy_database_url(get_settings().database_url)
    if url.startswith("postgresql"):
        # psycopg3: disable prepared statements so the engine works behind
        # Supabase PgBouncer in transaction pooling mode.
        return create_engine(
            url,
            pool_pre_ping=True,
            connect_args={"prepare_threshold": None},
        )
    return create_engine(url, pool_pre_ping=True)


def _sqlalchemy_database_url(database_url: str) -> str:
    if database_url.startswith("postgres://"):
        return database_url.replace("postgres://", "postgresql+psycopg://", 1)
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return database_url


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine())


def get_session() -> Iterator[Session]:
    with get_session_factory()() as session:
        yield session
