"""Invalid movements are refused, a refused movement leaves nothing behind, transactions are isolated from
each other, and opposite-order locking is resolved without losing or inventing stock (TEST-01).

What the other files already prove is not repeated: overdrawing and simultaneous dispenses are in
test_stock_rules.py and test_fefo.py, the append-only ledger in test_ledger_immutability.py, receiving rules
in test_receiving_rules.py.

Part 1 runs in rolled-back transactions on the seed data (lot ZBS: 100 units, expires 2017-01-01).
Parts 2 to 4 use the `stock` database (lot BAT00001: 70 units, BAT00002: 50 units, employee EMP001).
"""
import threading
from datetime import datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from db_support import CHECK_FAILS, FOREIGN_KEY_FAILS, TRIGGER_SIGNAL, build, error_code, error_message, insert

NEGATIVE = "negative batch balance"


# ---------------------------------------------------------------------------- part 1: invalid movements
def movement(refs, n, kind, qty, **changes):
    return {**build("InventoryTransaction", n, refs), "TransactionType": kind, "QuantityChange": qty, **changes}


def balance_of(conn, refs):
    return int(conn.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = :b"), {"b": refs["bat"]}))


def refuse(conn, row, code, message):
    with pytest.raises(DBAPIError) as info:
        insert(conn, "InventoryTransaction", row)
    assert error_code(info.value) == code
    assert message in error_message(info.value)


@pytest.mark.parametrize("kind, qty, message", [
    ("DISPENSE", 5, "Negative transaction type requires negative QuantityChange"),
    ("EXPIRATION", 5, "Negative transaction type requires negative QuantityChange"),
    ("DAMAGE", 5, "Negative transaction type requires negative QuantityChange"),
    ("ADJUSTMENT_NEG", 5, "Negative transaction type requires negative QuantityChange"),
    ("ADJUSTMENT_POS", -5, "Positive transaction type requires positive QuantityChange"),
    ("RECEIPT", -5, "Positive transaction type requires positive QuantityChange"),
    ("OPENING_BALANCE", -5, "Positive transaction type requires positive QuantityChange"),
])
def test_a_movement_whose_sign_does_not_match_its_type_is_refused(conn, refs, kind, qty, message):
    refuse(conn, movement(refs, "X1", kind, qty, RxNumber="RX1"), TRIGGER_SIGNAL, message)
    assert balance_of(conn, refs) == 100


@pytest.mark.parametrize("kind", ["DISPENSE", "EXPIRATION", "DAMAGE", "ADJUSTMENT_NEG"])
def test_every_kind_of_outflow_is_refused_when_it_exceeds_the_balance(conn, refs, kind):
    refuse(conn, movement(refs, "X2", kind, -101, RxNumber="RX2", TransactionTimestamp=datetime(2016, 1, 1)),
           TRIGGER_SIGNAL, NEGATIVE)
    assert balance_of(conn, refs) == 100


def test_the_whole_balance_can_be_taken_and_then_nothing_more(conn, refs):
    insert(conn, "InventoryTransaction", movement(refs, "X3", "DAMAGE", -100))
    assert balance_of(conn, refs) == 0
    refuse(conn, movement(refs, "X4", "ADJUSTMENT_NEG", -1), TRIGGER_SIGNAL, NEGATIVE)
    insert(conn, "InventoryTransaction", movement(refs, "X5", "ADJUSTMENT_POS", 3))  # stock can come back
    assert balance_of(conn, refs) == 3


def test_a_dispense_needs_a_prescription_number(conn, refs):
    refuse(conn, movement(refs, "X6", "DISPENSE", -1, RxNumber=None, TransactionTimestamp=datetime(2016, 1, 1)),
           TRIGGER_SIGNAL, "Dispense transaction requires RxNumber")


def test_a_dispense_on_or_after_the_expiration_date_is_refused(conn, refs):
    for n, day in (("X7", datetime(2017, 1, 1, 0, 0)), ("X8", datetime(2018, 5, 5))):  # expires 2017-01-01
        refuse(conn, movement(refs, n, "DISPENSE", -1, RxNumber="RX7", TransactionTimestamp=day),
               TRIGGER_SIGNAL, "Cannot dispense expired stock")
    insert(conn, "InventoryTransaction", movement(refs, "X9", "DISPENSE", -1, RxNumber="RX7",
                                                  TransactionTimestamp=datetime(2016, 12, 31, 23, 59)))  # the day before is fine


@pytest.mark.parametrize("changes", [
    {"BatchID": "ZNOPE"},
    {"EmployeeID": "ZNOPE"},
    {"TransactionType": "ZNOPE"},
])
def test_a_movement_that_points_to_something_that_does_not_exist_is_refused(conn, refs, changes):
    with pytest.raises(DBAPIError) as info:
        insert(conn, "InventoryTransaction", movement(refs, "XA", "ADJUSTMENT_POS", 1, **changes))
    assert error_code(info.value) in (FOREIGN_KEY_FAILS, TRIGGER_SIGNAL)
    assert balance_of(conn, refs) == 100


def test_a_movement_of_zero_units_is_refused(conn, refs):
    """The trigger answers first (zero is neither positive nor negative); the CHECK constraint is the second guard."""
    with pytest.raises(DBAPIError) as info:
        insert(conn, "InventoryTransaction", movement(refs, "XB", "ADJUSTMENT_POS", 0))
    assert error_code(info.value) in (TRIGGER_SIGNAL, CHECK_FAILS)


# ---------------------------------------------------------------------------- part 2: atomicity
POST = text(
    "INSERT INTO InventoryTransaction (TransactionID, BatchID, TransactionType, QuantityChange, "
    "TransactionTimestamp, RxNumber, EmployeeID) "
    "VALUES (:id, :batch, :kind, :qty, '2015-11-06 09:00:00', :rx, 'EMP001')"
)


def post(conn, tx_id, batch="BAT00001", qty=-10, kind="DISPENSE"):
    conn.execute(POST, {"id": tx_id, "batch": batch, "qty": qty, "kind": kind,
                        "rx": f"RX-{tx_id}" if kind == "DISPENSE" else None})


def balance(eng, batch):
    with eng.connect() as conn:
        value = conn.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = :b"), {"b": batch})
        conn.rollback()
    return int(value)


def ledger_rows(eng):
    with eng.connect() as conn:
        value = conn.scalar(text("SELECT COUNT(*) FROM InventoryTransaction"))
        conn.rollback()
    return int(value)


def test_a_refused_movement_undoes_only_itself_and_the_caller_rolls_back_the_rest(stock, connect):
    """A multi-movement transaction (two lots) fails on its last movement: after the rollback nothing remains."""
    before = ledger_rows(stock)
    conn = connect()
    tx = conn.begin()
    post(conn, "TXA1", "BAT00001", -10)
    post(conn, "TXA2", "BAT00002", -10)
    with pytest.raises(DBAPIError) as info:
        post(conn, "TXA3", "BAT00001", -61)  # 70 - 10 - 61 < 0
    assert NEGATIVE in str(info.value)
    # The refusal removed the third row only; the first two are still part of the open transaction.
    assert conn.scalar(text("SELECT COUNT(*) FROM InventoryTransaction WHERE TransactionID LIKE 'TXA%'")) == 2
    tx.rollback()

    assert ledger_rows(stock) == before
    assert (balance(stock, "BAT00001"), balance(stock, "BAT00002")) == (70, 50)


def test_a_committed_transaction_posts_every_movement_together(stock, connect):
    conn = connect()
    with conn.begin():
        post(conn, "TXB1", "BAT00001", -10)
        post(conn, "TXB2", "BAT00002", -10)
    assert (balance(stock, "BAT00001"), balance(stock, "BAT00002")) == (60, 40)


# ---------------------------------------------------------------------------- part 3: isolation
def test_an_uncommitted_movement_is_invisible_to_others_and_vanishes_on_rollback(stock, connect):
    writer, reader = connect(), connect()
    tx = writer.begin()
    post(writer, "TXC1", qty=-30)
    seen = reader.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = 'BAT00001'"))
    reader.rollback()
    assert int(seen) == 70  # no dirty read
    tx.rollback()
    assert balance(stock, "BAT00001") == 70


def test_a_reader_keeps_a_consistent_view_while_a_movement_is_committed(stock, connect):
    reader, writer = connect(), connect()
    reader.begin()
    first = reader.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = 'BAT00001'"))
    with writer.begin():
        post(writer, "TXD1", qty=-30)
    again = reader.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = 'BAT00001'"))
    reader.rollback()
    assert (int(first), int(again)) == (70, 70)  # repeatable read inside one transaction
    assert balance(stock, "BAT00001") == 40  # a new transaction sees the committed movement


def test_a_reader_never_waits_for_a_writer(stock, connect):
    writer, reader = connect(), connect()
    tx = writer.begin()
    post(writer, "TXE1", qty=-30)  # holds the lot lock
    done = threading.Event()

    def read():
        reader.scalar(text("SELECT SUM(QuantityOnHand) FROM vw_batch_balance"))
        reader.rollback()
        done.set()

    thread = threading.Thread(target=read)
    thread.start()
    assert done.wait(timeout=5), "plain reads must not be blocked by an open movement"
    tx.rollback()
    thread.join(timeout=5)


# ---------------------------------------------------------------------------- part 4: more concurrency
def race(stock, jobs):
    """Run each (name, function(conn)) at the same moment; return {name: 'accepted' or the error text}."""
    start = threading.Barrier(len(jobs))
    results = {}

    def run(name, job):
        with stock.connect() as conn:
            start.wait(timeout=10)
            try:
                with conn.begin():
                    job(conn)
                results[name] = "accepted"
            except DBAPIError as exc:
                results[name] = str(exc.orig.args[1])

    threads = [threading.Thread(target=run, args=job) for job in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


def test_different_kinds_of_outflow_share_the_same_stock(stock):
    """Balance 70: a dispense, a damage write-off and a negative adjustment of 40 each, at the same moment."""
    results = race(stock, [
        ("dispense", lambda c: post(c, "TXF1", qty=-40)),
        ("damage", lambda c: post(c, "TXF2", qty=-40, kind="DAMAGE")),
        ("adjustment", lambda c: post(c, "TXF3", qty=-40, kind="ADJUSTMENT_NEG")),
    ])
    assert sorted(results.values()).count("accepted") == 1, results
    assert all(NEGATIVE in r for r in results.values() if r != "accepted")
    assert balance(stock, "BAT00001") == 30


def test_an_outflow_and_an_inflow_at_the_same_moment_both_count(stock):
    """70 units: take 70 while 30 are added. Whatever the order, the balance ends at 30 and nothing is lost."""
    results = race(stock, [
        ("out", lambda c: post(c, "TXG1", qty=-70)),
        ("in", lambda c: post(c, "TXG2", qty=30, kind="ADJUSTMENT_POS")),
    ])
    assert results["in"] == "accepted"
    assert results["out"] == "accepted"  # 70 - 70 = 0 is allowed in either order
    assert balance(stock, "BAT00001") == 30


def test_opposite_lock_order_is_settled_by_a_deadlock_error_and_a_retry_finishes_the_work(stock, connect):
    """Two transactions each need both lots, in opposite order. MySQL ends one with error 1213; running that
    transaction again (what app.db.run_with_retry does) completes it. No stock is lost or invented."""
    first_lot_done = threading.Barrier(2)
    outcomes = {}

    def transfer(name, lots):
        conn = connect()
        for attempt in range(1, 4):
            tx = conn.begin()
            try:
                post(conn, f"{name}{attempt}A", lots[0], -5)
                if attempt == 1:
                    first_lot_done.wait(timeout=10)  # both hold one lot before asking for the other
                post(conn, f"{name}{attempt}B", lots[1], -5)
                tx.commit()
                outcomes[name] = ("committed", attempt)
                return
            except DBAPIError as exc:
                tx.rollback()
                outcomes.setdefault(f"{name}-errors", []).append(exc.orig.args[0])

    t1 = threading.Thread(target=transfer, args=("P", ["BAT00001", "BAT00002"]))
    t2 = threading.Thread(target=transfer, args=("Q", ["BAT00002", "BAT00001"]))
    t1.start()
    t2.start()
    t1.join(timeout=40)
    t2.join(timeout=40)

    assert outcomes["P"][0] == "committed" and outcomes["Q"][0] == "committed", outcomes
    errors = outcomes.get("P-errors", []) + outcomes.get("Q-errors", [])
    assert errors == [1213], outcomes  # exactly one deadlock, and nothing else went wrong
    # Both transfers took 5 from each lot, once: 70 - 10 and 50 - 10.
    assert (balance(stock, "BAT00001"), balance(stock, "BAT00002")) == (60, 40)
