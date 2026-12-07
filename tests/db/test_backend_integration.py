"""The backend (app/) working against a real MySQL database built by the migrations.

Uses the `stock` fixture of conftest.py: lots BAT00001 (70 units, expires 2017-01-01) and BAT00002
(50 units, expires 2017-06-01) of medication MED001, and the reference clock at 2015-11-05 09:00.
The unit tests of tests/test_services.py use a fake database; these tests prove the same code
against the real schema, triggers and views.
"""
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.db import make_session_factory, run_with_retry, session_scope
from app.repositories import InventoryRepository
from app.services import InsufficientStockError, InventoryService

ROOT = __import__("pathlib").Path(__file__).resolve().parents[2]
CLOCK = datetime(2015, 11, 5, 9, 0)


@pytest.fixture
def factory(stock):
    return make_session_factory(stock)


def balances(stock):
    with stock.connect() as conn:
        rows = dict(conn.execute(text("SELECT BatchID, QuantityOnHand FROM vw_batch_balance WHERE MedicationID = 'MED001'")).all())
        conn.rollback()
    return int(rows["BAT00001"]), int(rows["BAT00002"])


def dispense(session, quantity, rx="RX-I1", employee="EMP001"):
    return InventoryService(session).dispense(
        pharmacy_id="LOC001", medication_id="MED001", quantity=quantity, rx_number=rx, employee_id=employee)


# ------------------------------------------------------------------------------ reading
def test_the_repository_reads_the_real_views(factory):
    with session_scope(factory) as session:
        repo = InventoryRepository(session)
        assert repo.reference_timestamp() == CLOCK
        summary = {s.medication_id: s for s in repo.inventory_summary("LOC001")}
        assert summary["MED001"].display_name == "Amoxicillin 500 mg"
        assert summary["MED001"].quantity_on_hand == 120
        assert summary["MED001"].inventory_value == Decimal("132.5")
        batches = repo.eligible_batches("LOC001", "MED001")
        assert [(b.batch_id, b.quantity_on_hand, b.expiration_date) for b in batches] == [
            ("BAT00001", 70, date(2017, 1, 1)), ("BAT00002", 50, date(2017, 6, 1))]


# ----------------------------------------------------------------------------- dispensing
def test_a_dispense_takes_from_the_lots_in_fefo_order_and_posts_real_movements(factory, stock):
    with session_scope(factory) as session:
        results = dispense(session, 100, rx="RX-I2", employee="EMP002")
    assert [(r.batch_id, r.quantity_change, r.resulting_balance) for r in results] == [
        ("BAT00001", -70, 0), ("BAT00002", -30, 20)]
    assert balances(stock) == (0, 20)
    with stock.connect() as conn:
        rows = conn.execute(text("SELECT BatchID, TransactionType, QuantityChange, TransactionTimestamp, RxNumber, EmployeeID "
                                 "FROM InventoryTransaction WHERE RxNumber = 'RX-I2' ORDER BY BatchID")).all()
        conn.rollback()
    assert [tuple(r) for r in rows] == [
        ("BAT00001", "DISPENSE", -70, CLOCK, "RX-I2", "EMP002"),  # no time given: the reference clock
        ("BAT00002", "DISPENSE", -30, CLOCK, "RX-I2", "EMP002")]


def test_asking_for_more_than_the_usable_stock_is_refused_and_writes_nothing(factory, stock):
    with pytest.raises(InsufficientStockError):
        with session_scope(factory) as session:
            dispense(session, 121, rx="RX-I3")
    assert balances(stock) == (70, 50)


def test_a_lot_that_expired_is_not_used(factory, stock):
    """At 2017-03-01 lot BAT00001 (expired 2017-01-01) is out of the queue; only BAT00002 is left."""
    with session_scope(factory) as session:
        results = InventoryService(session).dispense(
            pharmacy_id="LOC001", medication_id="MED001", quantity=10, rx_number="RX-I4", employee_id="EMP001",
            at=datetime(2017, 3, 1, 9, 0))
    assert [r.batch_id for r in results] == ["BAT00002"]


def test_the_backend_dispense_and_the_sql_procedure_agree(factory):
    """The same request gives the same movements whether Python or sp_dispense_fefo allocates it.
    Both run on the same stock, each in a transaction that is rolled back."""
    session = factory()
    try:
        python_result = [(r.batch_id, r.quantity_change) for r in dispense(session, 85, rx="RX-PY")]
        session.rollback()
        sql_rows = session.execute(text("CALL sp_dispense_fefo('LOC001', 'MED001', 85, 'RX-SQL', 'EMP001', NULL)")).fetchall()
        sql_result = [(r[2], -r[5]) for r in sql_rows]
        session.rollback()
    finally:
        session.close()
    assert python_result == sql_result == [("BAT00001", -70), ("BAT00002", -15)]


def test_a_dispense_before_the_reference_clock_judges_the_lots_at_that_time(factory):
    """At 2015-10-25 12:00 lot BAT00002 has not arrived yet (it arrives 2015-11-04): only BAT00001 can be used."""
    with session_scope(factory) as session:
        results = InventoryService(session).dispense(
            pharmacy_id="LOC001", medication_id="MED001", quantity=70, rx_number="RX-I5", employee_id="EMP001",
            at=datetime(2015, 10, 25, 12, 0))
    assert [r.batch_id for r in results] == ["BAT00001"]


# --------------------------------------------------------------------- several people at once
def test_eight_simultaneous_dispenses_never_overdraw_and_fail_cleanly(factory, stock):
    """120 units usable and 8 people each ask for 20: exactly 6 can be served."""
    start = threading.Barrier(8)

    def person(number):
        start.wait(timeout=10)
        try:
            run_with_retry(factory, lambda session: dispense(session, 20, rx=f"RX-P{number}"))
            return "served"
        except InsufficientStockError:
            return "refused"

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(person, range(8)))  # any other exception would be raised here

    assert results.count("served") == 6 and results.count("refused") == 2
    assert balances(stock) == (0, 0)
    with stock.connect() as conn:
        dispensed = conn.scalar(text("SELECT -SUM(QuantityChange) FROM InventoryTransaction WHERE RxNumber LIKE 'RX-P%'"))
        conn.rollback()
    assert int(dispensed) == 120


def test_a_transaction_with_an_old_view_of_the_stock_is_served_from_the_lots_that_really_have_stock(factory, stock):
    """B read the data first (an old snapshot that shows 70 units in BAT00001). A then empties BAT00001 and
    commits. B asks for only 10: it must be served from BAT00002, not refused because of the old numbers."""
    b = factory()
    try:
        b.scalar(text("SELECT COUNT(*) FROM InventoryTransaction"))  # B's snapshot is taken here
        with session_scope(factory) as a:
            dispense(a, 70, rx="RX-A")  # empties BAT00001
        results = dispense(b, 10, rx="RX-B")
        b.commit()
    finally:
        b.close()
    assert [(r.batch_id, r.quantity_change) for r in results] == [("BAT00002", -10)]
    assert balances(stock) == (0, 40)


# ------------------------------------------------------------------------------ command line
def run_cli(stock, *args):
    env = {"DATABASE_URL": stock.url.render_as_string(hide_password=False), "PATH": "/usr/bin:/bin"}
    return subprocess.run([sys.executable, "-m", "app", *args], capture_output=True, text=True, cwd=ROOT, env=env)


def test_the_command_line_shows_stock_and_dispenses(stock):
    stock_out = run_cli(stock, "stock")
    assert stock_out.returncode == 0 and "Amoxicillin 500 mg" in stock_out.stdout, stock_out.stderr

    fefo_out = run_cli(stock, "fefo", "MED001")
    assert fefo_out.returncode == 0 and fefo_out.stdout.index("BAT00001") < fefo_out.stdout.index("BAT00002")

    served = run_cli(stock, "dispense", "MED001", "10", "--rx", "RX-CLI", "--employee", "EMP001")
    assert served.returncode == 0 and "BAT00001" in served.stdout, served.stderr
    assert balances(stock) == (60, 50)
