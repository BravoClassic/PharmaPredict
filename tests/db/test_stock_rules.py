"""Stock rules of the ledger trigger, including several people posting at the same time.

Each test gets its own database (pharmapredict_stock_test), built by the migrations and loaded with
the small valid workbook of tests/etl. Lot BAT00001 holds 70 units and lot BAT00002 holds 50.
Needs permission to create pharmapredict_* databases.
"""
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import DBAPIError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "etl"))
from etl_support import to_frames, valid_rows  # noqa: E402

from db_support import alembic_config  # noqa: E402
from workbook_etl.load import build_rows, load  # noqa: E402
from workbook_etl.validate import validate_and_convert  # noqa: E402

DB = "pharmapredict_stock_test"
NEGATIVE = "negative batch balance"

POST = text(
    "INSERT INTO InventoryTransaction (TransactionID, BatchID, TransactionType, QuantityChange, "
    "TransactionTimestamp, RxNumber, EmployeeID) "
    "VALUES (:id, :batch, 'DISPENSE', :qty, '2015-11-06 09:00:00', :rx, 'EMP001')"
)


@pytest.fixture
def stock(engine):
    """A database with the schema and the small workbook, and an engine for it."""
    try:
        with engine.begin() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {DB}"))
            conn.execute(text(f"CREATE DATABASE {DB} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"))
    except DBAPIError:
        pytest.skip("the database user cannot create pharmapredict_* databases")
    url = engine.url.set(database=DB)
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
        conn.execute(text(f"DROP DATABASE IF EXISTS {DB}"))


@pytest.fixture
def connect(stock):
    """Open connections for a test. Whatever happens, they are rolled back and closed afterwards,
    so a failing test cannot leave a transaction open and block the database from being dropped."""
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


def post(conn, tx_id, batch="BAT00001", qty=-50):
    conn.execute(POST, {"id": tx_id, "batch": batch, "qty": qty, "rx": f"RX-{tx_id}"})


def balance(eng, batch="BAT00001"):
    with eng.connect() as conn:
        value = conn.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = :b"), {"b": batch})
        conn.rollback()
    return int(value)


def test_the_starting_balances_are_what_the_tests_assume(stock):
    assert (balance(stock, "BAT00001"), balance(stock, "BAT00002")) == (70, 50)


def test_a_dispense_that_exceeds_the_balance_is_rejected(stock):
    with stock.connect() as conn, pytest.raises(DBAPIError) as info:
        post(conn, "TXNX", qty=-71)
    assert NEGATIVE in str(info.value)
    assert balance(stock) == 70


def test_a_second_dispense_waits_for_the_first_and_is_then_rejected(stock, connect):
    """Balance 70; two people each dispense 50 at the same moment. Only one can succeed."""
    a, b = connect(), connect()
    first = a.begin()
    post(a, "TXNA")  # not committed yet
    outcome = {}

    def second():
        try:
            with b.begin():
                post(b, "TXNB")
            outcome["result"] = "accepted"
        except DBAPIError as exc:
            outcome["result"] = str(exc.orig.args[1])
        outcome["finished"] = time.monotonic()

    thread = threading.Thread(target=second)
    thread.start()
    time.sleep(1.0)
    assert thread.is_alive(), "the second movement should wait while the first one is open"
    committed_at = time.monotonic()
    first.commit()
    thread.join(timeout=15)

    assert NEGATIVE in outcome["result"]
    assert outcome["finished"] >= committed_at
    assert balance(stock) == 20


def test_a_transaction_with_an_old_view_of_the_ledger_is_still_checked_against_the_latest_balance(stock, connect):
    """B read the ledger first, so its snapshot is old. Another person then spends 50 and commits."""
    a, b = connect(), connect()
    second = b.begin()
    b.scalar(text("SELECT COUNT(*) FROM InventoryTransaction"))  # B's snapshot is taken here
    with a.begin():
        post(a, "TXNA")
    with pytest.raises(DBAPIError) as info:
        post(b, "TXNB")
    second.rollback()
    assert NEGATIVE in str(info.value)
    assert balance(stock) == 20


def test_movements_on_different_lots_do_not_wait_for_each_other(stock, connect):
    a, b = connect(), connect()
    first = a.begin()
    post(a, "TXNA", "BAT00001")  # holds the lock of lot BAT00001, uncommitted
    done = threading.Event()

    def other_lot():
        with b.begin():
            post(b, "TXNB", "BAT00002", qty=-10)
        done.set()

    thread = threading.Thread(target=other_lot)
    thread.start()
    assert done.wait(timeout=5), "a movement on another lot must not wait"
    first.commit()
    thread.join(timeout=5)
    assert (balance(stock, "BAT00001"), balance(stock, "BAT00002")) == (20, 40)


def test_twelve_simultaneous_dispenses_never_overdraw_the_lot(stock):
    """12 people each dispense 10 units from a lot with 70: exactly 7 succeed and the lot ends at 0."""
    start = threading.Barrier(12)

    def dispense(number):
        with stock.connect() as conn:
            start.wait(timeout=10)
            try:
                with conn.begin():
                    post(conn, f"TXN{number:03d}", qty=-10)
                return "accepted"
            except DBAPIError as exc:
                return str(exc.orig.args[1])

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(dispense, range(12)))

    assert results.count("accepted") == 7
    assert all(NEGATIVE in r for r in results if r != "accepted"), results
    assert balance(stock) == 0
