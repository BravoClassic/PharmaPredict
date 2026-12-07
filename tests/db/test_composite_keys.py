"""Composite foreign keys of ReceiptItem (business invariant 3).

A received item must belong to the same purchase order as its receipt and as the order
line it fulfils. The database enforces this with two composite foreign keys.
"""
import pytest
from sqlalchemy.exc import DBAPIError

from db_support import FOREIGN_KEY_FAILS, build, error_code, error_message, insert


@pytest.fixture
def other_order(conn, refs):
    """A second purchase order with one line, different from the seed order."""
    po = insert(conn, "PurchaseOrder", build("PurchaseOrder", "X", refs))
    line = insert(conn, "PurchaseOrderItem", {
        **build("PurchaseOrderItem", "X", refs),
        "PurchaseOrderID": po["PurchaseOrderID"],
        "LineNumber": 1,
    })
    return {"po": po["PurchaseOrderID"], "poi": line["POItemID"]}


def test_item_for_a_line_of_the_same_order_is_accepted(conn, refs):
    insert(conn, "ReceiptItem", build("ReceiptItem", "C1", refs))  # must not raise


def test_several_items_may_fulfil_the_same_line(conn, refs):
    """Partial deliveries: one order line can be received more than once."""
    insert(conn, "ReceiptItem", build("ReceiptItem", "C2", refs))
    insert(conn, "ReceiptItem", build("ReceiptItem", "C3", refs))  # must not raise


def test_line_of_another_order_is_rejected(conn, refs, other_order):
    """The receipt belongs to the seed order but the line belongs to another one."""
    row = {**build("ReceiptItem", "C4", refs), "POItemID": other_order["poi"]}

    with pytest.raises(DBAPIError) as info:
        insert(conn, "ReceiptItem", row)

    assert error_code(info.value) == FOREIGN_KEY_FAILS
    assert "fk_ri_po_item" in error_message(info.value)


def test_item_declaring_another_order_than_its_receipt_is_rejected(conn, refs, other_order):
    """The line and the declared order agree, but the receipt belongs to a different order."""
    row = {
        **build("ReceiptItem", "C5", refs),
        "POItemID": other_order["poi"],
        "PurchaseOrderID": other_order["po"],
    }

    with pytest.raises(DBAPIError) as info:
        insert(conn, "ReceiptItem", row)

    assert error_code(info.value) == FOREIGN_KEY_FAILS
    assert "fk_ri_receipt" in error_message(info.value)
