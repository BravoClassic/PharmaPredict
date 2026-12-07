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


# ---------------------------------------------------------------- a fixed copy of the loaded workbook, for the tests of the real data
REFERENCE_DB = "pharmapredict_reference"
REFERENCE_SIGNATURE = (93_197, 514_016)  # ledger rows and sum of all lot balances of the workbook


@pytest.fixture(scope="session")
def reference_engine(engine):
    """A database that holds exactly the synthetic workbook, whatever happens to the demonstration database.

    The application writes to the database of .env (a demonstration changes its stock for good), so tests that check the
    real figures must not read it. This copy is built once from the migrations and the workbook (about 40 seconds), kept
    between runs, and rebuilt when it is missing, out of date or different. It is only ever read. The tests are skipped
    when the workbook or the permission to create pharmapredict_* databases is missing."""
    import sys
    from pathlib import Path

    from alembic.script import ScriptDirectory
    from alembic import command
    from sqlalchemy import create_engine
    from sqlalchemy.exc import DBAPIError

    from db_support import alembic_config

    root = Path(__file__).resolve().parents[2]
    workbook = root / "data" / "Hinkle_Pharmacy_Synthetic_Dataset.xlsx"
    url = engine.url.set(database=REFERENCE_DB)
    head = ScriptDirectory.from_config(alembic_config(url)).get_current_head()

    def current() -> bool:
        try:
            eng = create_engine(url)
            with eng.connect() as conn:
                version = conn.scalar(text("SELECT version_num FROM alembic_version"))
                signature = tuple(int(v) for v in conn.execute(text(
                    "SELECT COUNT(*), COALESCE(SUM(QuantityChange), 0) FROM InventoryTransaction")).one())
                conn.rollback()
            eng.dispose()
            return version == head and signature == REFERENCE_SIGNATURE
        except Exception:
            return False

    if not current():
        if not workbook.exists():
            pytest.skip("the workbook is not in data/, so the real-data tests cannot build their reference database")
        try:
            with engine.begin() as conn:
                conn.execute(text(f"DROP DATABASE IF EXISTS {REFERENCE_DB}"))
                conn.execute(text(f"CREATE DATABASE {REFERENCE_DB} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"))
        except DBAPIError:
            pytest.skip("the database user cannot create pharmapredict_* databases")
        command.upgrade(alembic_config(url), "head")
        sys.path.insert(0, str(root / "scripts"))
        from workbook_etl.load import build_rows, load
        from workbook_etl.validate import load_validated

        report, converted = load_validated(workbook)
        assert report.accepted, report.summary_lines()
        eng = create_engine(url)
        load(eng, build_rows(converted))
        eng.dispose()
        assert current(), "the reference database does not match the workbook after loading it"

    eng = create_engine(url)
    yield eng
    eng.dispose()
