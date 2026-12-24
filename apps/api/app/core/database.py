import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.core.config import get_settings


@lru_cache
def engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def worker_engine() -> Engine:
    return create_engine(get_settings().worker_database_url, pool_pre_ping=True)


@contextmanager
def workspace_session(workspace_id: uuid.UUID) -> Iterator[Session]:
    """One transaction that can only see and write this workspace's rows."""
    with Session(engine(), expire_on_commit=False) as s, s.begin():
        # set_config(..., true) lasts until the transaction ends, so pooled connections stay clean.
        s.execute(text("select set_config('app.workspace_id', :w, true)"), {"w": str(workspace_id)})
        yield s


@contextmanager
def system_session() -> Iterator[Session]:
    """For the login tables, which are read before a workspace is known."""
    with Session(engine(), expire_on_commit=False) as s, s.begin():
        yield s
