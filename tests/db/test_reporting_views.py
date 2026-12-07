"""Reporting views of migration 0007 (docs/ERD_AUDIT.md D-21, D-22, D-23), checked against values worked
out by hand. Every test runs in a transaction that is rolled back.

Reference time 2030-06-15 09:00 (set by a movement on another lot). Medication ZMS at pharmacy ZPS:

    lot A  opening 2000 units at 0.10, expires 2031-01-01
           dispensed 300 (06-10) and 150 (05-20)  -> inside the 30 days that end at the reference time
           dispensed 200 (05-10)                  -> before them, not counted
           ADJUSTMENT_NEG 50                      -> not a dispense, not counted
           balance 1300; with the seed lot ZBS (100 expired units at 0.05) the value is 135.00

    purchase orders (10 units per package)
      ZOS  line ZIS: 10 ordered, 1 received, expected 2015-11-04   -> stale back-order (older than 30 days)
      ZO1  line ZMS: 8 ordered, 3 received, expected 06-17         -> 5 outstanding = 50 units, valid
           line ZMS2: 4 ordered, 0 received                        -> PARTIAL order
      ZO2  line ZMS: 2 ordered, 2 received                         -> RECEIVED
      ZO3  line ZMS: 6 ordered, 0 received, expected 06-14         -> OPEN, 60 units, valid
"""
from datetime import date, datetime

import pytest
from sqlalchemy import text

from db_support import build, insert

CLOCK = datetime(2030, 6, 15, 9, 0)


def post(conn, refs, n, batch, kind, qty, when, rx=None):
    insert(conn, "InventoryTransaction", {
        **build("InventoryTransaction", n, refs), "BatchID": batch, "TransactionType": kind,
        "QuantityChange": qty, "TransactionTimestamp": when, "RxNumber": rx})


def add_lot(conn, refs, n, expires, units, **changes):
    row = {**build("InventoryBatch", n, refs), "ExpirationDate": expires, **changes}
    insert(conn, "InventoryBatch", row)
    post(conn, refs, f"O{n}", row["BatchID"], "OPENING_BALANCE", units, datetime(2015, 10, 19, 7, 0))
    return row["BatchID"]


def add_po(conn, refs, n, ordered_on, expected, lines):
    """lines: (medication, packages ordered, packages received) per line, in order."""
    insert(conn, "PurchaseOrder", {**build("PurchaseOrder", n, refs), "OrderDate": ordered_on, "ExpectedDate": expected})
    po = f"ZO{n}"
    if any(received for _, _, received in lines):
        insert(conn, "Receipt", {**build("Receipt", n, refs), "PurchaseOrderID": po,
                                  "ReceiptTimestamp": datetime(2030, 6, 12, 10, 0)})
    for i, (med, ordered, received) in enumerate(lines, start=1):
        item = f"ZI{n}{i}"
        insert(conn, "PurchaseOrderItem", {**build("PurchaseOrderItem", item[2:], refs), "POItemID": item,
               "PurchaseOrderID": po, "LineNumber": i, "MedicationID": med, "PackagesOrdered": ordered})
        if received:
            insert(conn, "ReceiptItem", {**build("ReceiptItem", f"{n}{i}", refs), "ReceiptID": f"ZR{n}",
                   "POItemID": item, "PurchaseOrderID": po, "PackagesReceived": received})


@pytest.fixture
def world(conn, refs):
    clock_lot = add_lot(conn, refs, "K", date(2031, 6, 1), 1, MedicationID=refs["med3"])
    post(conn, refs, "CLK", clock_lot, "ADJUSTMENT_POS", 1, CLOCK)
    lot = add_lot(conn, refs, "A", date(2031, 1, 1), 2000, UnitCost=0.10)
    post(conn, refs, "D1", lot, "DISPENSE", -300, datetime(2030, 6, 10, 10, 0), rx="RX1")
    post(conn, refs, "D2", lot, "DISPENSE", -150, datetime(2030, 5, 20, 10, 0), rx="RX2")
    post(conn, refs, "D3", lot, "DISPENSE", -200, datetime(2030, 5, 10, 10, 0), rx="RX3")
    post(conn, refs, "N1", lot, "ADJUSTMENT_NEG", -50, datetime(2030, 6, 1, 10, 0))
    m, m2 = refs["med"], refs["med2"]
    insert(conn, "PharmacyMedication", build("PharmacyMedication", "U1", refs))  # medication ZMS2, no usage
    add_po(conn, refs, "1", date(2030, 6, 10), date(2030, 6, 17), [(m, 8, 3), (m2, 4, 0)])
    add_po(conn, refs, "2", date(2030, 6, 1), date(2030, 6, 3), [(m, 2, 2)])
    add_po(conn, refs, "3", date(2030, 6, 1), date(2030, 6, 14), [(m, 6, 0)])
    return {**refs, "lot": lot}


def one(conn, sql, **params):
    return conn.execute(text(sql), params).one()


def set_policy(conn, refs, reorder_point, target_days):
    conn.execute(text("UPDATE PharmacyMedication SET ReorderPoint = :r, TargetDaysOnHand = :t "
                      "WHERE PharmacyID = :p AND MedicationID = :m"),
                 {"r": reorder_point, "t": target_days, "p": refs["ph"], "m": refs["med"]})


# ------------------------------------------------------------------ purchase order status
def test_po_line_status_counts_packages_and_outstanding(conn, world):
    rows = {r[0]: r[1:] for r in conn.execute(text(
        "SELECT POItemID, PackagesOrdered, PackagesReceived, PackagesOutstanding, LineStatus "
        "FROM vw_po_line_status WHERE PurchaseOrderID IN ('ZOS','ZO1','ZO2','ZO3')"))}
    assert rows["ZIS"] == (10, 1, 9, "PARTIAL")
    assert rows["ZI11"] == (8, 3, 5, "PARTIAL")
    assert rows["ZI12"] == (4, 0, 4, "OPEN")
    assert rows["ZI21"] == (2, 2, 0, "RECEIVED")
    assert rows["ZI31"] == (6, 0, 6, "OPEN")


def test_po_status_is_one_row_per_order(conn, world):
    rows = {r[0]: r[1:] for r in conn.execute(text(
        "SELECT PurchaseOrderID, LineCount, PackagesOrdered, PackagesReceived, PackagesOutstanding, POStatus "
        "FROM vw_po_status WHERE PurchaseOrderID IN ('ZOS','ZO1','ZO2','ZO3')"))}
    assert rows == {
        "ZOS": (1, 10, 1, 9, "PARTIAL"),
        "ZO1": (2, 12, 3, 9, "PARTIAL"),  # one line partly received, another untouched
        "ZO2": (1, 2, 2, 0, "RECEIVED"),
        "ZO3": (1, 6, 0, 6, "OPEN"),
    }


def test_every_order_appears_once_and_its_totals_match_its_lines(conn, engine):
    """Holds on any data, also on the loaded workbook."""
    orders = conn.execute(text("SELECT COUNT(*) FROM PurchaseOrder WHERE PurchaseOrderID IN (SELECT PurchaseOrderID FROM PurchaseOrderItem)")).scalar()
    assert conn.execute(text("SELECT COUNT(*) FROM vw_po_status")).scalar() == orders
    assert conn.execute(text(
        "SELECT COUNT(*) FROM vw_po_status s JOIN (SELECT PurchaseOrderID, SUM(PackagesReceived) r, SUM(PackagesOutstanding) o, COUNT(*) n "
        "FROM vw_po_line_status GROUP BY PurchaseOrderID) l USING (PurchaseOrderID) "
        "WHERE s.PackagesReceived <> l.r OR s.PackagesOutstanding <> l.o OR s.LineCount <> l.n")).scalar() == 0


# ------------------------------------------------------------------ valid on-order units (D-23)
def units_on_order(conn, refs, med=None):
    return conn.execute(text("SELECT UnitsOnOrder, LinesOnOrder, EarliestExpectedDate FROM vw_units_on_order "
                             "WHERE PharmacyID = :p AND MedicationID = :m"),
                        {"p": refs["ph"], "m": med or refs["med"]}).one_or_none()


def test_a_stale_back_order_is_not_counted_but_recent_lines_are(conn, world):
    units, lines, earliest = units_on_order(conn, world)
    assert (int(units), int(lines), earliest) == (110, 2, date(2030, 6, 14))  # ZO1 50 + ZO3 60; ZOS (90) ignored


@pytest.mark.parametrize("expected, counted", [(date(2030, 5, 16), True), (date(2030, 5, 15), False)])
def test_the_expected_date_window_is_30_days_before_the_reference_time(conn, world, expected, counted):
    conn.execute(text("UPDATE PurchaseOrder SET ExpectedDate = :d WHERE PurchaseOrderID = 'ZOS'"), {"d": expected})
    assert int(units_on_order(conn, world)[0]) == (200 if counted else 110)  # ZOS adds 9 x 10 = 90


def test_units_on_order_are_kept_per_medication(conn, world):
    assert units_on_order(conn, world, world["med2"])[0] == 40  # ZI12: 4 packages of 10 on PO ZO1


# ------------------------------------------------------------------ low stock with on-order units (D-21)
def low(conn, refs):
    return refs["med"] in {r[0] for r in conn.execute(
        text("SELECT MedicationID FROM vw_low_stock WHERE PharmacyID = :p"), {"p": refs["ph"]})}


def test_units_on_order_count_towards_the_reorder_point(conn, world):
    # usable 1300 + on order 110 = 1410
    set_policy(conn, world, 1409, 30)
    assert not low(conn, world)
    set_policy(conn, world, 1410, 30)
    assert low(conn, world)  # at the point, not above it


def test_a_stale_order_does_not_hide_a_shortage(conn, world):
    set_policy(conn, world, 1350, 30)  # with ZOS counted it would be 1500 and not low
    conn.execute(text("UPDATE PurchaseOrder SET OrderDate = '2030-04-01', ExpectedDate = '2030-04-02' WHERE PurchaseOrderID = 'ZO3'"))  # now stale
    assert low(conn, world)  # 1300 + 50 = 1350


# ------------------------------------------------------------------ usage, reorder suggestion, turnover
def test_usage_counts_only_dispenses_inside_the_30_days(conn, world):
    units, cost = one(conn, "SELECT UnitsDispensed30d, CostDispensed30d FROM vw_usage_30d "
                            "WHERE PharmacyID = :p AND MedicationID = :m", p=world["ph"], m=world["med"])
    assert (int(units), float(cost)) == (450, pytest.approx(45.0))  # 300 + 150; not the 200 of May 10, not the adjustment


def suggestion(conn, refs):
    return one(conn, "SELECT UsableQuantity, UnitsOnOrder, AvgDailyUsage30d, NeedsReorder, SuggestedPackages, SuggestedUnits "
                     "FROM vw_reorder_suggestion WHERE PharmacyID = :p AND MedicationID = :m", p=refs["ph"], m=refs["med"])


def test_the_suggestion_covers_the_target_days_and_rounds_up_to_whole_packages(conn, world):
    set_policy(conn, world, 1500, 121)  # 15 a day x 121 = 1815; minus 1300 usable and 110 on order = 405
    usable, on_order, avg, needs, packages, units = suggestion(conn, world)
    assert (int(usable), int(on_order), float(avg), int(needs)) == (1300, 110, pytest.approx(15.0), 1)
    assert (int(packages), int(units)) == (41, 410)  # 40.5 packages of 10 -> 41


def test_nothing_is_suggested_while_the_stock_is_above_the_reorder_point(conn, world):
    set_policy(conn, world, 1000, 121)
    _, _, _, needs, packages, units = suggestion(conn, world)
    assert (int(needs), int(packages), int(units)) == (0, 0, 0)


def test_nothing_is_suggested_when_the_stock_already_covers_the_target(conn, world):
    set_policy(conn, world, 1500, 30)  # needs 450 only
    _, _, _, needs, packages, _ = suggestion(conn, world)
    assert (int(needs), int(packages)) == (1, 0)  # flagged by the reorder point, but the target is already covered


def test_turnover_and_days_of_supply(conn, world):
    value, units, days, turnover = one(
        conn, "SELECT InventoryValue, UnitsDispensed30d, DaysOfSupply, AnnualizedTurnover FROM vw_inventory_turnover "
              "WHERE PharmacyID = :p AND MedicationID = :m", p=world["ph"], m=world["med"])
    assert float(value) == pytest.approx(135.0)  # 1300 x 0.10 + 100 expired x 0.05
    assert int(units) == 450
    assert float(days) == pytest.approx(1300 / 15)
    assert float(turnover) == pytest.approx(45.0 * 365 / 30 / 135.0)


def test_a_medication_that_was_never_dispensed_has_no_days_of_supply(conn, world):
    days, turnover, cost = one(
        conn, "SELECT DaysOfSupply, AnnualizedTurnover, CostDispensed30d FROM vw_inventory_turnover "
              "WHERE PharmacyID = :p AND MedicationID = :m", p=world["ph"], m=world["med2"])
    assert days is None and turnover is None and float(cost) == 0.0  # no stock, so no value to divide by


# ------------------------------------------------------------------ detail views
def test_transaction_detail_values_each_movement_at_its_lot_cost(conn, world):
    lot, med, cost, value = one(conn, "SELECT LotNumber, MedicationID, UnitCost, ValueChange FROM vw_transaction_detail "
                                      "WHERE TransactionID = 'ZTD1'")
    assert (lot, med, float(cost), float(value)) == ("ZLOTA", world["med"], pytest.approx(0.10), pytest.approx(-30.0))


def test_the_value_changes_of_the_ledger_add_up_to_the_inventory_value(conn, engine):
    """Holds on any data: the ledger valued per movement equals the valued balances of the lots."""
    by_movement = conn.execute(text("SELECT COALESCE(SUM(ValueChange),0) FROM vw_transaction_detail")).scalar()
    by_balance = conn.execute(text("SELECT COALESCE(SUM(InventoryValue),0) FROM vw_batch_balance")).scalar()
    assert float(by_movement) == pytest.approx(float(by_balance))


def test_receipt_item_units_multiply_packages_by_the_package_size(conn, world):
    rows = {r[0]: r[1:] for r in conn.execute(text(
        "SELECT ReceiptItemID, PackagesReceived, PackageSize, UnitsReceived FROM vw_receipt_item_units "
        "WHERE ReceiptItemID IN ('ZCS','ZC11','ZC21')"))}
    assert rows == {"ZCS": (1, 10, 10), "ZC11": (3, 10, 30), "ZC21": (2, 10, 20)}


def test_below_the_reorder_point_ignores_the_units_on_order(conn, world):
    """Usable 1300, on order 110: at a reorder point of 1350 the stock is below it, yet the order covers the gap."""
    set_policy(conn, world, 1350, 30)
    below, needs = one(conn, "SELECT BelowReorderPoint, NeedsReorder FROM vw_reorder_suggestion "
                             "WHERE PharmacyID = :p AND MedicationID = :m", p=world["ph"], m=world["med"])
    assert (int(below), int(needs)) == (1, 0)
    set_policy(conn, world, 1299, 30)
    below, _ = one(conn, "SELECT BelowReorderPoint, NeedsReorder FROM vw_reorder_suggestion "
                         "WHERE PharmacyID = :p AND MedicationID = :m", p=world["ph"], m=world["med"])
    assert int(below) == 0
