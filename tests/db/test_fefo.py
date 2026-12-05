"""First-expired-first-out: the queue view and the dispense procedure.

The scenario (built inside a transaction that is rolled back) has, for medication ZMS at pharmacy ZPS:

    lot  expires      received    units  in the queue?
    A    2031-01-01   2015-10-19    50   yes, last
    B    2030-09-01   2015-10-19    30   yes, first
    C    2030-09-01   2015-11-01    20   yes, second (same expiry as B, received later)
    D    2030-06-01   2015-10-19    40   no: expired (the reference time is 2030-06-15)
    E    2030-08-01   2015-10-19     0   no: empty (10 units, all dispensed)
    ZBS  2017-01-01   2015-10-19   100   no: expired (the seed lot)

plus lots of another medication and of another pharmacy, to show that each queue is separate.
"""
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
import random

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from db_support import TRIGGER_SIGNAL, build, error_code, error_message, insert

CLOCK = datetime(2030, 6, 15, 9, 0)


def add_lot(conn, refs, n, expires, units, received=date(2015, 10, 19), **changes):
    row = {**build("InventoryBatch", n, refs), "ExpirationDate": expires, "DateReceived": received, **changes}
    insert(conn, "InventoryBatch", row)
    insert(conn, "InventoryTransaction", {
        **build("InventoryTransaction", f"O{n}", refs), "BatchID": row["BatchID"],
        "TransactionType": "OPENING_BALANCE", "QuantityChange": units,
        "TransactionTimestamp": datetime(2015, 10, 19, 7, 0),
    })
    return row["BatchID"]


@pytest.fixture
def scenario(conn, refs):
    lots = {
        "A": add_lot(conn, refs, "A", date(2031, 1, 1), 50),
        "B": add_lot(conn, refs, "B", date(2030, 9, 1), 30),
        "C": add_lot(conn, refs, "C", date(2030, 9, 1), 20, received=date(2015, 11, 1)),
        "D": add_lot(conn, refs, "D", date(2030, 6, 1), 40),
        "E": add_lot(conn, refs, "E", date(2030, 8, 1), 10),
    }
    insert(conn, "InventoryTransaction", {  # empties lot E
        **build("InventoryTransaction", "EOUT", refs), "BatchID": lots["E"], "TransactionType": "DISPENSE",
        "QuantityChange": -10, "TransactionTimestamp": datetime(2015, 11, 1, 9, 0), "RxNumber": "RX-E",
    })
    lots["other medication"] = add_lot(conn, refs, "F", date(2030, 12, 1), 5, MedicationID=refs["med2"])
    other_pharmacy = insert(conn, "Pharmacy", build("Pharmacy", "2", refs))["PharmacyID"]
    lots["other pharmacy"] = add_lot(conn, refs, "G", date(2030, 11, 1), 7, PharmacyID=other_pharmacy)
    # a movement dated 2030-06-15 on a separate lot makes it the latest ledger time: the reference clock
    clock_lot = add_lot(conn, refs, "K", date(2031, 6, 1), 1, MedicationID=refs["med3"])
    insert(conn, "InventoryTransaction", {
        **build("InventoryTransaction", "CLK", refs), "BatchID": clock_lot, "TransactionType": "ADJUSTMENT_POS",
        "QuantityChange": 1, "TransactionTimestamp": CLOCK,
    })
    lots["pharmacy2"] = other_pharmacy
    return lots


def queue(conn, med, pharmacy):
    rows = conn.execute(text(
        "SELECT BatchID, FefoRank, QuantityOnHand, QuantityAhead, CumulativeQuantity, DaysToExpiry "
        "FROM vw_fefo_queue WHERE PharmacyID = :p AND MedicationID = :m ORDER BY FefoRank"),
        {"p": pharmacy, "m": med}).all()
    return [(b, int(r), int(q), int(a), int(c), int(d)) for b, r, q, a, c, d in rows]


def balance(conn, batch):
    return int(conn.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = :b"), {"b": batch}))


# ----------------------------------------------------------------------------- the view
def test_the_queue_lists_usable_lots_in_fefo_order_with_running_totals(conn, refs, scenario):
    days = lambda d: (d - CLOCK.date()).days
    assert queue(conn, refs["med"], refs["ph"]) == [
        (scenario["B"], 1, 30, 0, 30, days(date(2030, 9, 1))),
        (scenario["C"], 2, 20, 30, 50, days(date(2030, 9, 1))),
        (scenario["A"], 3, 50, 50, 100, days(date(2031, 1, 1))),
    ]


def test_expired_and_empty_lots_are_not_in_the_queue(conn, refs, scenario):
    in_queue = {row[0] for row in queue(conn, refs["med"], refs["ph"])}
    assert scenario["D"] not in in_queue  # expired, still holds 40 units
    assert scenario["E"] not in in_queue  # empty
    assert refs["bat"] not in in_queue  # the seed lot expired in 2017
    assert balance(conn, scenario["D"]) == 40 and balance(conn, scenario["E"]) == 0


def test_a_tie_on_the_expiration_date_goes_to_the_lot_received_first(conn, refs, scenario):
    order = [row[0] for row in queue(conn, refs["med"], refs["ph"])]
    assert order.index(scenario["B"]) < order.index(scenario["C"])


def test_each_medication_and_pharmacy_has_its_own_queue(conn, refs, scenario):
    assert queue(conn, refs["med2"], refs["ph"]) == [(scenario["other medication"], 1, 5, 0, 5, (date(2030, 12, 1) - CLOCK.date()).days)]
    assert [row[:2] for row in queue(conn, refs["med"], scenario["pharmacy2"])] == [(scenario["other pharmacy"], 1)]


def test_the_queue_contains_exactly_the_eligible_lots(conn, refs, scenario):
    eligible = {r[0] for r in conn.execute(text("SELECT BatchID FROM vw_fefo_eligible WHERE MedicationID = :m AND PharmacyID = :p"),
                                           {"m": refs["med"], "p": refs["ph"]})}
    assert eligible == {row[0] for row in queue(conn, refs["med"], refs["ph"])}


def test_a_lot_that_is_used_up_leaves_the_queue(conn, refs, scenario):
    insert(conn, "InventoryTransaction", {
        **build("InventoryTransaction", "USEB", refs), "BatchID": scenario["B"], "TransactionType": "DISPENSE",
        "QuantityChange": -30, "TransactionTimestamp": datetime(2015, 11, 2, 9, 0), "RxNumber": "RX-B",
    })
    assert [row[:2] for row in queue(conn, refs["med"], refs["ph"])] == [(scenario["C"], 1), (scenario["A"], 2)]


# ------------------------------------------------------------------------ the procedure
def dispense(conn, refs, quantity, rx="RX-T1", employee=None, at=None):
    result = conn.execute(text("CALL sp_dispense_fefo(:ph, :med, :q, :rx, :emp, :at)"), {
        "ph": refs["ph"], "med": refs["med"], "q": quantity, "rx": rx, "emp": employee or refs["emp"], "at": at})
    return [tuple(r) for r in result.fetchall()]


def movements(conn, rx):
    return conn.execute(text("SELECT BatchID, QuantityChange, TransactionTimestamp, EmployeeID FROM InventoryTransaction "
                             "WHERE RxNumber = :rx ORDER BY QuantityChange"), {"rx": rx}).all()


def test_a_dispense_takes_from_the_lots_in_fefo_order(conn, refs, scenario):
    rows = dispense(conn, refs, 70)
    assert [(r[0], r[2], r[5]) for r in rows] == [(1, scenario["B"], 30), (2, scenario["C"], 20), (3, scenario["A"], 20)]
    assert [balance(conn, scenario[k]) for k in "BCA"] == [0, 0, 30]


def test_the_movements_are_posted_with_the_prescription_employee_and_reference_time(conn, refs, scenario):
    dispense(conn, refs, 35, rx="RX-T2")
    rows = movements(conn, "RX-T2")
    assert sorted((b, int(q)) for b, q, _, _ in rows) == [(scenario["B"], -30), (scenario["C"], -5)]
    assert {(ts, emp) for _, _, ts, emp in rows} == {(CLOCK, refs["emp"])}  # no time given: the reference clock


def test_a_dispense_can_use_exactly_all_the_usable_stock(conn, refs, scenario):
    assert len(dispense(conn, refs, 100)) == 3
    assert queue(conn, refs["med"], refs["ph"]) == []


def test_asking_for_more_than_the_usable_stock_writes_nothing(conn, refs, scenario):
    with pytest.raises(DBAPIError) as info:
        dispense(conn, refs, 101, rx="RX-T3")
    assert error_code(info.value) == TRIGGER_SIGNAL
    assert "Insufficient stock: 101 requested, 100 available" in error_message(info.value)
    assert movements(conn, "RX-T3") == []
    assert [balance(conn, scenario[k]) for k in "BCA"] == [30, 20, 50]


def test_expired_and_empty_lots_are_never_used_even_when_the_stock_is_short(conn, refs, scenario):
    dispense(conn, refs, 100)  # everything usable
    with pytest.raises(DBAPIError):
        dispense(conn, refs, 1, rx="RX-T4")  # D still holds 40 expired units, but they are not usable
    assert balance(conn, scenario["D"]) == 40 and balance(conn, refs["bat"]) == 100


def test_a_dispense_at_an_earlier_time_can_use_a_lot_that_had_not_expired_yet(conn, refs, scenario):
    rows = dispense(conn, refs, 40, rx="RX-T5", at=datetime(2030, 5, 1, 8, 0))  # D expires on 2030-06-01
    assert [(r[2], r[5]) for r in rows] == [(scenario["D"], 40)]


def test_lots_received_after_the_dispense_time_are_not_used(conn, refs, scenario):
    at = datetime(2015, 10, 25, 12, 0)  # lot C arrives on 2015-11-01
    rows = dispense(conn, refs, 220, rx="RX-T6", at=at)  # the seed lot (100), D (40), B (30), A (50)
    assert [r[2] for r in rows] == [refs["bat"], scenario["D"], scenario["B"], scenario["A"]]
    with pytest.raises(DBAPIError) as info:
        dispense(conn, refs, 1, rx="RX-T7", at=at)
    assert "0 available" in error_message(info.value)


@pytest.mark.parametrize("kwargs,message", [
    ({"quantity": 0}, "greater than zero"),
    ({"rx": ""}, "needs an Rx number"),
    ({"rx": "   "}, "needs an Rx number"),
    ({"employee": "NOBODY"}, "employee does not exist"),
])
def test_invalid_requests_are_refused_before_anything_is_written(conn, refs, scenario, kwargs, message):
    args = {"quantity": 10, "rx": "RX-T8", **kwargs}
    with pytest.raises(DBAPIError) as info:
        dispense(conn, refs, args["quantity"], rx=args["rx"], employee=args.get("employee"))
    assert message in error_message(info.value)
    assert conn.scalar(text("SELECT COUNT(*) FROM InventoryTransaction WHERE TransactionType = 'DISPENSE' AND TransactionTimestamp = :t"), {"t": CLOCK}) == 0


def test_the_other_medication_and_pharmacy_are_not_touched(conn, refs, scenario):
    dispense(conn, refs, 100)
    assert balance(conn, scenario["other medication"]) == 5 and balance(conn, scenario["other pharmacy"]) == 7


def test_the_procedure_can_be_called_again_after_a_refused_request(conn, refs, scenario):
    with pytest.raises(DBAPIError):
        dispense(conn, refs, 500, rx="RX-T9")
    assert len(dispense(conn, refs, 10, rx="RX-T10")) == 1


# ----------------------------------------------------------------- several people at once
AT = datetime(2015, 11, 6, 9, 0)  # lots BAT00001 (70 units, expires 2017-01-01) and BAT00002 (50, 2017-06-01)


def stock_dispense(conn, quantity, number):
    result = conn.execute(text("CALL sp_dispense_fefo('LOC001', 'MED001', :q, :rx, 'EMP001', :at)"),
                          {"q": quantity, "rx": f"RX-C{number}", "at": AT})
    return [tuple(r) for r in result.fetchall()]


def stock_balances(eng):
    with eng.connect() as conn:
        rows = dict(conn.execute(text("SELECT BatchID, QuantityOnHand FROM vw_batch_balance WHERE MedicationID = 'MED001'")).all())
        conn.rollback()
    return int(rows["BAT00001"]), int(rows["BAT00002"])


def test_a_second_dispense_waits_for_the_first_and_sees_what_is_left(stock, connect):
    """120 units usable. A takes 80 (not committed); B asks for 80 too and must wait, then be refused."""
    a, b = connect(), connect()
    first = a.begin()
    stock_dispense(a, 80, 1)
    outcome = {}

    def second():
        try:
            with b.begin():
                stock_dispense(b, 80, 2)
            outcome["result"] = "accepted"
        except DBAPIError as exc:
            outcome["result"] = str(exc.orig.args[1])

    thread = threading.Thread(target=second)
    thread.start()
    thread.join(timeout=1.0)
    assert thread.is_alive(), "the second dispense should wait for the first"
    first.commit()
    thread.join(timeout=15)
    assert "Insufficient stock: 80 requested, 40 available" in outcome["result"]
    assert stock_balances(stock) == (0, 40)


def test_sixteen_simultaneous_dispenses_never_overdraw_and_never_deadlock(stock):
    rng = random.Random(7)
    quantities = [rng.randint(1, 30) for _ in range(16)]
    start = threading.Barrier(16)

    def run(number):
        with stock.connect() as conn:
            start.wait(timeout=10)
            try:
                with conn.begin():
                    stock_dispense(conn, quantities[number], number)
                return ("accepted", quantities[number])
            except DBAPIError as exc:
                return (str(exc.orig.args[1]), quantities[number])

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(run, range(16)))
    accepted = sum(q for r, q in results if r == "accepted")
    assert all(r == "accepted" or r.startswith("Insufficient stock") for r, _ in results), results  # no deadlocks
    assert accepted <= 120
    assert sum(stock_balances(stock)) == 120 - accepted
    assert min(stock_balances(stock)) >= 0
    refused = [q for r, q in results if r != "accepted"]
    assert accepted > 0 and refused, results  # the scenario really has winners and losers
    # Requests are decided one after the other and stock only goes down, so a refused request was
    # bigger than what was left when it was decided, which is at least what is left at the end.
    assert all(q > 120 - accepted for q in refused)


def test_a_dispense_decides_with_the_latest_stock_even_with_an_old_view_of_the_data(stock, connect):
    """B read the ledger first (an old snapshot). A then dispenses 80 and commits. B asks for 80 too."""
    a, b = connect(), connect()
    second = b.begin()
    b.scalar(text("SELECT COUNT(*) FROM InventoryTransaction"))  # B's snapshot is taken here
    with a.begin():
        stock_dispense(a, 80, 1)
    with pytest.raises(DBAPIError) as info:
        stock_dispense(b, 80, 2)
    second.rollback()
    assert "Insufficient stock: 80 requested, 40 available" in str(info.value)
