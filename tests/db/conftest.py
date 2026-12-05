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


# ---------------------------------------------------------------- scratch database with data
STOCK_DB = "pharmapredict_stock_test"


@pytest.fixture
def stock(engine):
    """A throw-away database with the schema (built by the migrations) and the small valid workbook
    of tests/etl loaded. Lot BAT00001 holds 70 units and BAT00002 holds 50. Needs permission to create
    pharmapredict_* databases; the test is skipped without it."""
    import sys
    from pathlib import Path

    from alembic import command
    from sqlalchemy import create_engine, event
    from sqlalchemy.exc import DBAPIError

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "etl"))
    from etl_support import to_frames, valid_rows
    from db_support import alembic_config
    from workbook_etl.load import build_rows, load
    from workbook_etl.validate import validate_and_convert

    try:
        with engine.begin() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {STOCK_DB}"))
            conn.execute(text(f"CREATE DATABASE {STOCK_DB} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"))
    except DBAPIError:
        pytest.skip("the database user cannot create pharmapredict_* databases")
    url = engine.url.set(database=STOCK_DB)
    command.upgrade(alembic_config(url), "head")
    eng = create_engine(url, pool_size=20)

    @event.listens_for(eng, "connect")
    def short_lock_wait(dbapi_connection, _record):  # a stuck test fails instead of hanging
        cursor = dbapi_connection.cursor()
        cursor.execute("SET SESSION innodb_lock_wait_timeout = 10")
        cursor.close()

    _, converted = validate_and_convert(to_frames(valid_rows()))
    load(eng, build_rows(converted))
    yield eng
    eng.dispose()
    with engine.begin() as conn:
        conn.execute(text("SET SESSION lock_wait_timeout = 20"))  # fail instead of waiting for ever
        conn.execute(text(f"DROP DATABASE IF EXISTS {STOCK_DB}"))


@pytest.fixture
def connect(stock):
    """Open connections for a test. Whatever happens, they are rolled back and closed afterwards, so a
    failing test cannot leave a transaction open and block the database from being dropped."""
    opened = []

    def open_connection():
        conn = stock.connect()
        opened.append(conn)
        return conn

    yield open_connection
    for conn in opened:
        try:
            conn.rollback()
        finally:
            conn.close()
