"""Usable and expired stock in vw_inventory_summary, and the low-stock list built on it (D-21).

Scenario for medication ZMS at pharmacy ZPS (reference time 2030-06-15, set by a movement on another lot):

    lot  expires      units  usable?
    A    2031-01-01     50   yes
    D    2030-06-01     40   no, expired
    E    2030-06-15      7   no: it expires on the very day of the reference time
    ZBS  2017-01-01    100   no, expired (the seed lot)

so QuantityOnHand = 197 = 50 usable + 147 expired. Each test runs in a transaction that is rolled back.
"""
from datetime import date, datetime

import pytest
from sqlalchemy import text

from db_support import build, insert

CLOCK = datetime(2030, 6, 15, 9, 0)


def add_lot(conn, refs, n, expires, units, **changes):
    row = {**build("InventoryBatch", n, refs), "ExpirationDate": expires, **changes}
    insert(conn, "InventoryBatch", row)
    insert(conn, "InventoryTransaction", {
        **build("InventoryTransaction", f"O{n}", refs), "BatchID": row["BatchID"],
        "TransactionType": "OPENING_BALANCE", "QuantityChange": units,
        "TransactionTimestamp": datetime(2015, 10, 19, 7, 0)})
    return row["BatchID"]


@pytest.fixture
def stock_rows(conn, refs):
    add_lot(conn, refs, "A", date(2031, 1, 1), 50)
    add_lot(conn, refs, "D", date(2030, 6, 1), 40)
    add_lot(conn, refs, "E", date(2030, 6, 15), 7)
    clock_lot = add_lot(conn, refs, "K", date(2031, 6, 1), 1, MedicationID=refs["med3"])
    insert(conn, "InventoryTransaction", {
        **build("InventoryTransaction", "CLK", refs), "BatchID": clock_lot, "TransactionType": "ADJUSTMENT_POS",
        "QuantityChange": 1, "TransactionTimestamp": CLOCK})
    return refs


def summary(conn, refs, med=None):
    return conn.execute(text(
        "SELECT QuantityOnHand, UsableQuantity, ExpiredQuantity, EarliestActiveExpiration, InventoryValue "
        "FROM vw_inventory_summary WHERE PharmacyID = :p AND MedicationID = :m"),
        {"p": refs["ph"], "m": med or refs["med"]}).one()


def low_stock_ids(conn, refs):
    return {r[0] for r in conn.execute(text("SELECT MedicationID FROM vw_low_stock WHERE PharmacyID = :p"), {"p": refs["ph"]})}


def test_the_balance_is_split_into_usable_and_expired_stock(conn, stock_rows):
    on_hand, usable, expired, _, _ = summary(conn, stock_rows)
    assert (int(on_hand), int(usable), int(expired)) == (197, 50, 147)  # 100 (seed) + 50 + 40 + 7; expired = 100 + 40 + 7


def test_stock_in_a_lot_that_expires_today_is_already_expired(conn, stock_rows):
    """Lot E expires on 2030-06-15, the reference day: it is expired, as the FEFO queue also treats it."""
    expired_lots = conn.execute(text(
        "SELECT SUM(QuantityOnHand) FROM vw_batch_balance WHERE MedicationID = :m AND ExpirationDate = '2030-06-15'"),
        {"m": stock_rows["med"]}).scalar()
    assert int(expired_lots) == 7
    assert int(summary(conn, stock_rows)[2]) == 147  # lot E's 7 units are among the expired ones


def test_the_earliest_active_expiration_ignores_expired_lots(conn, stock_rows):
    assert summary(conn, stock_rows)[3] == date(2031, 1, 1)  # not 2017-01-01 (seed), 2030-06-01 or 2030-06-15


def test_the_value_still_counts_all_the_stock(conn, stock_rows):
    assert float(summary(conn, stock_rows)[4]) == pytest.approx((100 + 50 + 40 + 7) * 0.05)


def test_a_medication_with_only_expired_stock_has_no_usable_units_and_no_active_expiration(conn, stock_rows):
    refs = stock_rows
    insert(conn, "PharmacyMedication", {**build("PharmacyMedication", "U1", refs), "ReorderPoint": 1})  # medication med2
    add_lot(conn, refs, "X", date(2030, 6, 1), 10, MedicationID=refs["med2"])
    on_hand, usable, expired, earliest, _ = summary(conn, refs, refs["med2"])
    assert (int(on_hand), int(usable), int(expired), earliest) == (10, 0, 10, None)


def test_expired_stock_does_not_hide_a_shortage(conn, stock_rows):
    """197 units are on hand but only 50 are usable. With a reorder point of 60 the medication is low."""
    refs = stock_rows
    conn.execute(text("UPDATE PharmacyMedication SET ReorderPoint = 60 WHERE PharmacyID = :p AND MedicationID = :m"),
                 {"p": refs["ph"], "m": refs["med"]})
    assert refs["med"] in low_stock_ids(conn, refs)
    conn.execute(text("UPDATE PharmacyMedication SET ReorderPoint = 40 WHERE PharmacyID = :p AND MedicationID = :m"),
                 {"p": refs["ph"], "m": refs["med"]})
    assert refs["med"] not in low_stock_ids(conn, refs)  # 50 usable units are above 40


def test_a_medication_that_has_only_expired_stock_is_low(conn, stock_rows):
    refs = stock_rows
    insert(conn, "PharmacyMedication", {**build("PharmacyMedication", "U2", refs), "ReorderPoint": 1})
    add_lot(conn, refs, "Y", date(2030, 6, 1), 10, MedicationID=refs["med2"])
    assert refs["med2"] in low_stock_ids(conn, refs)  # 10 units on hand, none usable


def test_the_low_stock_list_carries_the_new_columns(conn, stock_rows):
    columns = [r[0] for r in conn.execute(text(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = DATABASE() "
        "AND table_name = 'vw_low_stock' ORDER BY ordinal_position"))]
    assert {"UsableQuantity", "ExpiredQuantity", "UnitsOnOrder"} <= set(columns)


def test_the_balance_always_equals_usable_plus_expired(conn, stock_rows):
    assert conn.scalar(text("SELECT COUNT(*) FROM vw_inventory_summary "
                            "WHERE QuantityOnHand <> UsableQuantity + ExpiredQuantity")) == 0


def test_usable_stock_equals_what_the_fefo_queue_can_dispense(conn, stock_rows):
    """One definition of 'usable': the summary and the FEFO queue must agree for every medication."""
    mismatches = conn.scalar(text(
        "SELECT COUNT(*) FROM vw_inventory_summary s "
        "LEFT JOIN (SELECT PharmacyID, MedicationID, SUM(QuantityOnHand) q FROM vw_fefo_queue "
        "           GROUP BY PharmacyID, MedicationID) f "
        "  ON f.PharmacyID = s.PharmacyID AND f.MedicationID = s.MedicationID "
        "WHERE s.UsableQuantity <> COALESCE(f.q, 0)"))
    assert mismatches == 0
