"""Receiving rules (docs/ERD_AUDIT.md D-17, D-18, D-20).

* A purchase order line cannot receive more packages than were ordered.
* A lot created by a receipt matches its purchase chain.
* The RECEIPT movement of a lot is packages x package size, and there is only one per lot.
* OPENING_BALANCE is only for opening lots, one each.

Most tests run in a rolled-back transaction on the seed data of conftest: order line ZIS orders 10
packages of 10 units and has received 1 (ZCS); lot ZBS is an opening lot of 100 units. The
concurrency tests use the `stock` database instead.
"""
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from db_support import TRIGGER_SIGNAL, build, error_code, error_message, insert, received_lot_values


def refused(conn, table, row, message):
    with pytest.raises(DBAPIError) as info:
        insert(conn, table, row)
    assert error_code(info.value) == TRIGGER_SIGNAL
    assert message in error_message(info.value)


def received_lot(refs, n, **changes):
    """A lot created by the seed receipt item, matching its purchase chain."""
    row = {**build("InventoryBatch", n, refs), **received_lot_values(refs), **changes}
    return row


def movement(refs, n, batch, kind, qty):
    return {**build("InventoryTransaction", n, refs), "BatchID": batch, "TransactionType": kind, "QuantityChange": qty}


# ------------------------------------------------------------ D-18: over-receipt
EXCEED = "would exceed the packages ordered"


def test_receiving_up_to_the_ordered_quantity_is_accepted(conn, refs):
    insert(conn, "ReceiptItem", {**build("ReceiptItem", "R1", refs), "PackagesReceived": 9})  # 1 + 9 = 10


def test_receiving_more_than_ordered_is_rejected(conn, refs):
    refused(conn, "ReceiptItem", {**build("ReceiptItem", "R2", refs), "PackagesReceived": 10}, EXCEED)  # 1 + 10 = 11


def test_the_limit_counts_every_earlier_receipt(conn, refs):
    insert(conn, "ReceiptItem", {**build("ReceiptItem", "R3", refs), "PackagesReceived": 5})
    refused(conn, "ReceiptItem", {**build("ReceiptItem", "R4", refs), "PackagesReceived": 5}, EXCEED)  # 1 + 5 + 5


def test_each_order_line_has_its_own_limit(conn, refs):
    other = insert(conn, "PurchaseOrderItem", build("PurchaseOrderItem", "L2", refs))  # orders 10 too
    insert(conn, "ReceiptItem", {**build("ReceiptItem", "R5", refs), "POItemID": other["POItemID"], "PackagesReceived": 10})


def test_raising_a_received_quantity_is_checked_against_the_limit(conn, refs):
    insert(conn, "ReceiptItem", {**build("ReceiptItem", "R6", refs), "PackagesReceived": 2})
    with pytest.raises(DBAPIError) as info:
        conn.execute(text("UPDATE ReceiptItem SET PackagesReceived = 10 WHERE ReceiptItemID = 'ZCR6'"))
    assert EXCEED in error_message(info.value)
    conn.execute(text("UPDATE ReceiptItem SET PackagesReceived = 9 WHERE ReceiptItemID = 'ZCR6'"))  # 1 + 9 = 10


def test_a_received_line_that_created_a_lot_cannot_change_quantity_or_line(conn, refs):
    insert(conn, "InventoryBatch", received_lot(refs, "F1"))
    with pytest.raises(DBAPIError) as info:
        conn.execute(text("UPDATE ReceiptItem SET PackagesReceived = 2 WHERE ReceiptItemID = :i"), {"i": refs["rci"]})
    assert "already created a lot cannot be changed" in error_message(info.value)
    conn.execute(text("UPDATE ReceiptItem SET PackagesReceived = 1 WHERE ReceiptItemID = :i"), {"i": refs["rci"]})  # unchanged


# ------------------------------------------------------------ D-17: lot against its purchase chain
def test_a_received_lot_that_matches_its_chain_is_accepted(conn, refs):
    insert(conn, "InventoryBatch", received_lot(refs, "G1"))


@pytest.mark.parametrize("column,value,message", [
    ("MedicationID", "ZMS2", "medication of the purchase order line"),
    ("UnitCost", 1.26, "unit cost of the purchase order line"),
    ("DateReceived", date(2015, 11, 5), "date of the receipt"),
])
def test_a_received_lot_that_differs_from_its_chain_is_rejected(conn, refs, column, value, message):
    refused(conn, "InventoryBatch", received_lot(refs, "G2", **{column: value}), message)


def test_a_received_lot_from_another_supplier_is_rejected(conn, refs):
    other = insert(conn, "Supplier", build("Supplier", "L1", refs))
    refused(conn, "InventoryBatch", received_lot(refs, "G3", SupplierID=other["SupplierID"]), "supplier of the purchase order")


def test_an_opening_lot_has_no_chain_and_is_not_checked(conn, refs):
    insert(conn, "InventoryBatch", {**build("InventoryBatch", "G4", refs), "UnitCost": 99, "SupplierID": refs["sup"]})


def test_the_chain_is_checked_again_when_a_received_lot_is_updated(conn, refs):
    insert(conn, "InventoryBatch", received_lot(refs, "G5"))
    with pytest.raises(DBAPIError) as info:
        conn.execute(text("UPDATE InventoryBatch SET UnitCost = 9 WHERE BatchID = 'ZBG5'"))
    assert "unit cost of the purchase order line" in error_message(info.value)
    conn.execute(text("UPDATE InventoryBatch SET LotNumber = 'RENAMED' WHERE BatchID = 'ZBG5'"))  # not part of the chain


def test_an_opening_lot_can_still_be_updated(conn, refs):
    conn.execute(text("UPDATE InventoryBatch SET UnitCost = 99 WHERE BatchID = :b"), {"b": refs["bat"]})


# ------------------------------------------------------------ D-20: RECEIPT and OPENING_BALANCE movements
def test_the_receipt_movement_is_packages_times_package_size(conn, refs):
    lot = insert(conn, "InventoryBatch", received_lot(refs, "H1"))
    insert(conn, "InventoryTransaction", movement(refs, "H1", lot["BatchID"], "RECEIPT", 10))  # 1 package x 10 units
    assert conn.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = :b"), {"b": lot["BatchID"]}) == 10


@pytest.mark.parametrize("quantity", [9, 11, 100])
def test_a_receipt_movement_with_another_quantity_is_rejected(conn, refs, quantity):
    lot = insert(conn, "InventoryBatch", received_lot(refs, "H2"))
    refused(conn, "InventoryTransaction", movement(refs, "H2", lot["BatchID"], "RECEIPT", quantity),
            "must equal the packages received times the package size")


def test_a_lot_cannot_be_received_twice(conn, refs):
    lot = insert(conn, "InventoryBatch", received_lot(refs, "H3"))
    insert(conn, "InventoryTransaction", movement(refs, "H3", lot["BatchID"], "RECEIPT", 10))
    refused(conn, "InventoryTransaction", movement(refs, "H3B", lot["BatchID"], "RECEIPT", 10), "already has its RECEIPT movement")


def test_a_receipt_movement_needs_a_lot_created_by_a_receipt(conn, refs):
    refused(conn, "InventoryTransaction", movement(refs, "H4", refs["bat"], "RECEIPT", 10), "needs a lot created by a receipt")


def test_an_opening_balance_is_only_for_opening_lots(conn, refs):
    lot = insert(conn, "InventoryBatch", received_lot(refs, "H5"))
    refused(conn, "InventoryTransaction", movement(refs, "H5", lot["BatchID"], "OPENING_BALANCE", 5), "applies only to opening lots")


def test_an_opening_lot_has_one_opening_balance(conn, refs):
    refused(conn, "InventoryTransaction", movement(refs, "H6", refs["bat"], "OPENING_BALANCE", 5), "already has its OPENING_BALANCE")
    other = insert(conn, "InventoryBatch", build("InventoryBatch", "H6", refs))
    insert(conn, "InventoryTransaction", movement(refs, "H6B", other["BatchID"], "OPENING_BALANCE", 50))  # the first one is fine


def test_other_movements_of_a_received_lot_are_not_affected(conn, refs):
    lot = insert(conn, "InventoryBatch", received_lot(refs, "H7"))
    insert(conn, "InventoryTransaction", movement(refs, "H7", lot["BatchID"], "RECEIPT", 10))
    insert(conn, "InventoryTransaction", movement(refs, "H7B", lot["BatchID"], "ADJUSTMENT_NEG", -3))
    assert conn.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = :b"), {"b": lot["BatchID"]}) == 7


# ------------------------------------------------------------ simultaneous receiving
def test_simultaneous_receipts_cannot_exceed_the_ordered_quantity(stock):
    """Order line POI000002 orders 4 packages and has received none. Six people each receive 1."""
    start = threading.Barrier(6)

    def receive(number):
        with stock.connect() as conn:
            start.wait(timeout=10)
            try:
                with conn.begin():
                    conn.execute(text(
                        "INSERT INTO ReceiptItem (ReceiptItemID, ReceiptID, POItemID, PurchaseOrderID, PackagesReceived) "
                        "VALUES (:id, 'RCV00001', 'POI000002', 'PO00001', 1)"), {"id": f"RCI9{number:04d}"})
                return "accepted"
            except DBAPIError as exc:
                return str(exc.orig.args[1])

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(receive, range(6)))
    assert results.count("accepted") == 4
    assert all(EXCEED in r for r in results if r != "accepted"), results
    with stock.connect() as conn:
        assert conn.scalar(text("SELECT SUM(PackagesReceived) FROM ReceiptItem WHERE POItemID = 'POI000002'")) == 4


def test_simultaneous_receipt_movements_of_one_lot_post_only_once(stock):
    """A lot is created for receipt item RCI000020 (1 package of 30 units). Two people post its RECEIPT at once."""
    with stock.begin() as conn:
        conn.execute(text("INSERT INTO ReceiptItem (ReceiptItemID, ReceiptID, POItemID, PurchaseOrderID, PackagesReceived) "
                          "VALUES ('RCI000020', 'RCV00001', 'POI000002', 'PO00001', 1)"))
        conn.execute(text("INSERT INTO InventoryBatch (BatchID, MedicationID, SupplierID, PharmacyID, ReceiptItemID, LotNumber, "
                          "DateReceived, ExpirationDate, UnitCost) VALUES ('BAT00020', 'MED002', 'SUP001', 'LOC001', "
                          "'RCI000020', 'LOT20', '2015-11-04', '2017-06-01', 0.5)"))
    start = threading.Barrier(2)

    def post(number):
        with stock.connect() as conn:
            start.wait(timeout=10)
            try:
                with conn.begin():
                    conn.execute(text(
                        "INSERT INTO InventoryTransaction (TransactionID, BatchID, TransactionType, QuantityChange, "
                        "TransactionTimestamp, EmployeeID) VALUES (:id, 'BAT00020', 'RECEIPT', 30, '2015-11-04 10:20:00', 'EMP002')"),
                        {"id": f"TXN9000{number}"})
                return "accepted"
            except DBAPIError as exc:
                return str(exc.orig.args[1])

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(post, range(2)))
    assert results.count("accepted") == 1
    assert any("already has its RECEIPT movement" in r for r in results)
    with stock.connect() as conn:
        assert conn.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = 'BAT00020'")) == 30


def test_a_receipt_is_checked_against_the_latest_total_even_with_an_old_view_of_the_data(stock, connect):
    """B read the data first, so its snapshot is old. A then receives 3 of the 4 packages ordered and commits."""
    a, b = connect(), connect()
    second = b.begin()
    b.scalar(text("SELECT COUNT(*) FROM ReceiptItem"))  # B's snapshot is taken here
    with a.begin():
        a.execute(text("INSERT INTO ReceiptItem (ReceiptItemID, ReceiptID, POItemID, PurchaseOrderID, PackagesReceived) "
                       "VALUES ('RCI000030', 'RCV00001', 'POI000002', 'PO00001', 3)"))
    with pytest.raises(DBAPIError) as info:
        b.execute(text("INSERT INTO ReceiptItem (ReceiptItemID, ReceiptID, POItemID, PurchaseOrderID, PackagesReceived) "
                       "VALUES ('RCI000031', 'RCV00001', 'POI000002', 'PO00001', 3)"))
    second.rollback()
    assert EXCEED in str(info.value)
