"""Fixtures for the database tests.

These tests need a MySQL server with the schema from ``db/schema.sql`` loaded, using the
connection settings of ``.env``. When the server or the schema is not available, every
test in this folder is skipped instead of failing, so the suite also runs on machines
without MySQL (for example the continuous-integration runner).
"""
from __future__ import annotations

import pytest
from sqlalchemy import text

from app.db import make_engine
from db_support import seed


@pytest.fixture(scope="session")
def engine():
    try:
        eng = make_engine()
        with eng.connect() as connection:
            loaded = connection.scalar(text(
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema = DATABASE() AND table_name = 'InventoryTransaction'"
            ))
    except Exception as exc:  # no server, wrong credentials, driver not installed
        pytest.skip(f"MySQL is not available ({exc.__class__.__name__})")
    if not loaded:
        pytest.skip("the schema from db/schema.sql is not loaded in the database")

    yield eng

    # Rolled-back inserts still consume AUTO_INCREMENT values. Reset the counter to the
    # first free value so the tests leave no trace.
    with eng.begin() as connection:
        connection.execute(text("ALTER TABLE Manufacturer AUTO_INCREMENT = 1"))
    eng.dispose()


@pytest.fixture
def conn(engine):
    """A connection inside a transaction that is always rolled back."""
    connection = engine.connect()
    transaction = connection.begin()
    try:
        yield connection
    finally:
        transaction.rollback()
        connection.close()


@pytest.fixture
def refs(conn):
    """Identifiers of a small valid data set, inserted for this test only."""
    return seed(conn)
