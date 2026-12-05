"""Database engine/session helpers."""
from __future__ import annotations

import os
import random
import time
from contextlib import contextmanager
from typing import Callable, Iterator, TypeVar

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

T = TypeVar("T")

# MySQL errors that mean "try the whole transaction again": the lock wait timed out, or this
# transaction was chosen as the victim of a deadlock. Nothing from the failed attempt is kept.
RETRYABLE_MYSQL_ERRORS = {1205, 1213}


def database_url() -> str:
    load_dotenv()
    explicit = os.getenv("DATABASE_URL")
    if explicit:
        return explicit

    host = os.getenv("MYSQL_HOST", "127.0.0.1")
    port = os.getenv("MYSQL_PORT", "3306")
    database = os.getenv("MYSQL_DATABASE", "pharmapredict")
    username = os.getenv("MYSQL_USERNAME", "pharmapredict_user")
    password = os.getenv("MYSQL_PASSWORD", "")
    return f"mysql+pymysql://{username}:{password}@{host}:{port}/{database}?charset=utf8mb4"


def make_engine(url: str | None = None) -> Engine:
    return create_engine(url or database_url(), pool_pre_ping=True, future=True)


def make_session_factory(engine: Engine | None = None) -> sessionmaker[Session]:
    engine = engine or make_engine()
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def is_retryable(exc: BaseException) -> bool:
    args = getattr(getattr(exc, "orig", None), "args", ())
    return isinstance(exc, DBAPIError) and bool(args) and args[0] in RETRYABLE_MYSQL_ERRORS


def run_with_retry(
    factory: sessionmaker[Session],
    work: Callable[[Session], T],
    *,
    attempts: int = 3,
    base_delay: float = 0.1,
) -> T:
    """Run ``work(session)`` in its own transaction, and run it again from the start (new session) when
    MySQL reports a lock wait timeout (1205) or a deadlock (1213). Any other error is raised at once.

    ``work`` must do all its database work through the session it is given, so that repeating it is safe.
    """
    for attempt in range(1, attempts + 1):
        try:
            with session_scope(factory) as session:
                return work(session)
        except DBAPIError as exc:
            if not is_retryable(exc) or attempt == attempts:
                raise
            time.sleep(base_delay * attempt * (1 + random.random()))
    raise AssertionError("unreachable")  # the loop either returns or raises
