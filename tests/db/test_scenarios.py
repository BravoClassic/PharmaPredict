"""The loaded workbook: opening/receipt split and the eight demo scenarios stay traceable (DATA-04).

These tests read the real data loaded by scripts/import_workbook.py, not a fixture, so they are skipped when
the database does not hold the full workbook. Scenario descriptions are fixtures of the synthetic data set
(invariant 8): each test says which statement of the description it checks. Two statements of the
descriptions do not match the data; the tests pin what the data really holds (docs/DATA_VALIDATION.md, V-1, V-2).
"""
import pytest
from sqlalchemy import text


@pytest.fixture
def real(conn):
    lots = conn.scalar(text("SELECT COUNT(*) FROM InventoryBatch"))
    tags = conn.scalar(text("SELECT COUNT(*) FROM ScenarioMetadata"))
    if (lots, tags) != (504, 8):
        pytest.skip("the full workbook is not loaded in this database")
    return conn


def q(conn, sql, **p):
    return conn.execute(text(sql), p).all()


def one(conn, sql, **p):
    return conn.execute(text(sql), p).one()


# ------------------------------------------------------------------ opening / receipt split
def test_opening_and_received_lots_split_as_in_the_source(real):
    assert q(real, "SELECT SourceType, COUNT(*) FROM InventoryBatch GROUP BY 1 ORDER BY 1") == [("OPENING", 124), ("RECEIPT", 380)]
    assert one(real, "SELECT COUNT(*) FROM InventoryBatch WHERE ReceiptItemID IS NULL")[0] == 124  # nullable link (invariant 2)


def test_every_lot_has_exactly_the_movement_of_its_origin(real):
    rows = q(real, "SELECT b.SourceType, t.TransactionType, COUNT(*), COUNT(DISTINCT b.BatchID), SUM(t.QuantityChange) "
                   "FROM InventoryBatch b JOIN InventoryTransaction t ON t.BatchID = b.BatchID "
                   "WHERE t.TransactionType IN ('OPENING_BALANCE','RECEIPT') GROUP BY 1, 2 ORDER BY 1")
    assert [(a, b, int(c), int(d), int(e)) for a, b, c, d, e in rows] == [
        ("OPENING", "OPENING_BALANCE", 124, 124, 1348586),
        ("RECEIPT", "RECEIPT", 380, 380, 3942102),
    ]  # one movement per lot, none crossed


def test_every_receipt_item_created_one_lot_and_every_medication_has_an_opening_lot(real):
    assert one(real, "SELECT COUNT(*) FROM ReceiptItem ri LEFT JOIN InventoryBatch b ON b.ReceiptItemID = ri.ReceiptItemID "
                     "WHERE b.BatchID IS NULL")[0] == 0
    assert one(real, "SELECT COUNT(DISTINCT MedicationID) FROM InventoryBatch WHERE SourceType = 'OPENING'")[0] == 60


def test_the_scenario_tags_are_the_eight_of_the_source_and_point_to_real_medications(real):
    assert q(real, "SELECT MedicationID, ScenarioTag FROM ScenarioMetadata ORDER BY 1, 2") == [
        ("MED012", "LOW_STOCK_WITH_REPLENISHMENT"), ("MED012", "SEASONAL_DEMAND"),
        ("MED028", "SEASONAL_DEMAND"), ("MED033", "HIGH_VALUE_BACKORDER_LOW_STOCK"),
        ("MED040", "LOW_STOCK_WITH_REPLENISHMENT"), ("MED047", "DEAD_STOCK"),
        ("MED048", "PACKAGE_SIZE_REVIEW"), ("MED050", "OVERSTOCK_EXPIRY_RISK")]
    assert one(real, "SELECT COUNT(*) FROM ScenarioMetadata s JOIN Medication m USING (MedicationID)")[0] == 8


# ------------------------------------------------------------------ the scenarios
@pytest.mark.parametrize("med, usable, reorder_point", [("MED012", 144, 150), ("MED040", 630, 1210), ("MED033", 111, 148)])
def test_low_stock_scenarios_are_below_the_reorder_point_with_an_order_in_flight(real, med, usable, reorder_point):
    got = one(real, "SELECT UsableQuantity, ReorderPoint, UnitsOnOrder, BelowReorderPoint, NeedsReorder "
                    "FROM vw_reorder_suggestion WHERE MedicationID = :m", m=med)
    assert (int(got[0]), int(got[1])) == (usable, reorder_point)
    assert int(got[2]) > 0 and int(got[3]) == 1  # below the point, with units on order
    assert int(got[4]) == 0  # and the order already covers the gap, so no new order is suggested


def test_the_shortage_scenario_ships_about_a_quarter_of_the_packages_after_10_october(real):
    after = one(real, "SELECT SUM(l.PackagesReceived) / SUM(l.PackagesOrdered) FROM vw_po_line_status l "
                      "JOIN PurchaseOrder po USING (PurchaseOrderID) WHERE l.MedicationID = 'MED033' AND po.OrderDate >= '2016-10-10'")[0]
    before = one(real, "SELECT SUM(l.PackagesReceived) / SUM(l.PackagesOrdered) FROM vw_po_line_status l "
                       "JOIN PurchaseOrder po USING (PurchaseOrderID) WHERE l.MedicationID = 'MED033' AND po.OrderDate < '2016-10-10'")[0]
    assert float(after) == pytest.approx(0.246, abs=0.001) and float(before) == 1.0
    assert one(real, "SELECT LineStatus FROM vw_po_line_status WHERE POItemID = 'POI000361'")[0] == "PARTIAL"  # the open, partly received order


def test_dead_stock_stops_after_30_april_and_the_last_lot_expires_in_january_2017(real):
    last = one(real, "SELECT MAX(TransactionTimestamp) FROM vw_transaction_detail WHERE MedicationID = 'MED047' "
                     "AND TransactionType = 'DISPENSE'")[0]
    assert str(last).startswith("2016-04-30")
    assert one(real, "SELECT COUNT(*) FROM vw_transaction_detail WHERE MedicationID = 'MED047' AND TransactionType = 'EXPIRATION'")[0] == 1
    assert q(real, "SELECT ExpirationDate, QuantityOnHand FROM vw_batch_balance WHERE MedicationID = 'MED047' AND QuantityOnHand > 0") == [
        (__import__("datetime").date(2017, 1, 20), 17780)]


def test_overstock_scenario_opened_with_about_700_days_of_supply_and_wrote_off_a_lot_in_june(real):
    opening = one(real, "SELECT SUM(QuantityChange) FROM vw_transaction_detail WHERE MedicationID = 'MED050' "
                        "AND TransactionType = 'OPENING_BALANCE'")[0]
    first_60_days = one(real, "SELECT -SUM(QuantityChange) FROM vw_transaction_detail WHERE MedicationID = 'MED050' "
                              "AND TransactionType = 'DISPENSE' AND TransactionTimestamp < '2015-12-18'")[0]
    assert int(opening) / (int(first_60_days) / 60) == pytest.approx(700, rel=0.01)
    assert [str(r[0])[:7] for r in q(real, "SELECT TransactionTimestamp FROM vw_transaction_detail "
                                           "WHERE MedicationID = 'MED050' AND TransactionType = 'EXPIRATION'")] == ["2016-06"]


def test_overstock_lot_holds_more_than_can_be_dispensed_before_it_expires(real):
    days, units, daily = one(real, "SELECT DATEDIFF(b.ExpirationDate, DATE(c.AsOfTimestamp)), b.QuantityOnHand, u.AvgDailyUsage30d "
                                   "FROM vw_batch_balance b CROSS JOIN vw_reference_clock c "
                                   "JOIN vw_reorder_suggestion u ON u.MedicationID = b.MedicationID "
                                   "WHERE b.MedicationID = 'MED050' AND b.ExpirationDate < '2017-01-01' AND b.QuantityOnHand > 0")
    assert int(units) > int(days) * float(daily)
    # V-1: the description says the lot expires on 30 Nov 2016; the data says 20 Nov 2016.
    assert one(real, "SELECT ExpirationDate FROM vw_batch_balance WHERE MedicationID = 'MED050' AND QuantityOnHand > 0 "
                     "AND ExpirationDate < '2017-01-01'")[0].isoformat() == "2016-11-20"


def test_package_size_scenario_buys_only_1000_unit_bottles_that_outlast_the_target(real):
    size, daily, target = one(real, "SELECT PackageSize, AvgDailyUsage30d, TargetDaysOnHand FROM vw_reorder_suggestion WHERE MedicationID = 'MED048'")
    assert one(real, "SELECT GROUP_CONCAT(DISTINCT PackageSize) FROM PurchaseOrderItem WHERE MedicationID = 'MED048'")[0] == "1000"
    assert int(size) / float(daily) > int(target)  # one bottle covers more than the target days


def monthly(conn, med):
    return {ym: int(u) for ym, u in q(conn, "SELECT DATE_FORMAT(TransactionTimestamp, '%Y-%m'), -SUM(QuantityChange) FROM vw_transaction_detail "
                                            "WHERE MedicationID = :m AND TransactionType = 'DISPENSE' GROUP BY 1", m=med)}


def test_seasonal_scenario_azithromycin_peaks_in_winter(real):
    usage = monthly(real, "MED012")
    full = {k: v for k, v in usage.items() if "2015-11" <= k <= "2016-10"}  # twelve complete months
    assert max(full, key=full.get) == "2016-01"
    assert full["2016-01"] > 1.4 * (sum(full.values()) / 12)  # at least the +40% of the description (the data shows about +66%)


def test_seasonal_scenario_albuterol_demand_rises_in_autumn_not_in_september(real):
    """V-2: the description says September; the data peaks in October, and September is not the maximum."""
    usage = monthly(real, "MED028")
    full = {k: v for k, v in usage.items() if "2015-11" <= k <= "2016-10"}
    assert max(full, key=full.get) == "2016-10"
    assert full["2016-09"] > full["2016-08"] and full["2016-09"] < full["2016-07"]
