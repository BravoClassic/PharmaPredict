"""Unique keys: a duplicate value is rejected, and null is allowed where it must be."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from db_support import (
    DUPLICATE_KEY, UNIQUE_KEYS, build, error_code, error_message, insert, received_lot_values,
)

# The two composite keys below are also covered by the primary key of their table, so
# MySQL always reports the primary key first. They exist as targets of the composite
# foreign keys of ReceiptItem and are checked for their definition instead.
IMPLIED_BY_PRIMARY_KEY = {"uq_poi_item_order", "uq_receipt_order"}

# index -> (table, changes to the first row, changes to the second row).
# The second row copies the unique columns of the first and keeps every other unique
# key different, so exactly one key is violated.
BEHAVIOR_CASES = {
    "uq_manufacturer_name": (
        "Manufacturer",
        lambda refs: {},
        lambda refs, a: {"ManufacturerName": a["ManufacturerName"]},
    ),
    "uq_medication_ndc": (
        "Medication",
        lambda refs: {},
        lambda refs, a: {"NDCNumber": a["NDCNumber"]},
    ),
    "uq_po_line": (
        "PurchaseOrderItem",
        lambda refs: {},
        lambda refs, a: {
            "PurchaseOrderID": a["PurchaseOrderID"],
            "LineNumber": a["LineNumber"],
            "MedicationID": refs["med3"],
        },
    ),
    "uq_po_medication": (
        "PurchaseOrderItem",
        lambda refs: {},
        lambda refs, a: {
            "PurchaseOrderID": a["PurchaseOrderID"],
            "MedicationID": a["MedicationID"],
            "LineNumber": 3,
        },
    ),
    "uq_batch_lot": (
        "InventoryBatch",
        lambda refs: {},
        lambda refs, a: {"LotNumber": a["LotNumber"]},
    ),
    "uq_batch_receipt_item": (
        "InventoryBatch",
        lambda refs: received_lot_values(refs),
        lambda refs, a: received_lot_values(refs),
    ),
}


def test_the_database_has_exactly_the_expected_unique_keys(conn):
    rows = conn.execute(text(
        "SELECT index_name, table_name, column_name FROM information_schema.statistics "
        "WHERE table_schema = DATABASE() AND non_unique = 0 AND index_name <> 'PRIMARY' "
        "ORDER BY index_name, seq_in_index"
    )).all()
    found = {}
    for index, table, column in rows:
        found.setdefault(index, (table, []))[1].append(column)
    assert found == UNIQUE_KEYS


@pytest.mark.parametrize("index", sorted(BEHAVIOR_CASES))
def test_duplicate_unique_value_is_rejected(conn, refs, index):
    table, first_changes, second_changes = BEHAVIOR_CASES[index]
    first = insert(conn, table, {**build(table, "U1", refs), **first_changes(refs)})
    second = {**build(table, "U2", refs), **second_changes(refs, first)}

    with pytest.raises(DBAPIError) as info:
        insert(conn, table, second)

    assert error_code(info.value) == DUPLICATE_KEY
    assert index in error_message(info.value)


def test_every_unique_key_is_covered_by_a_test():
    assert set(BEHAVIOR_CASES) | IMPLIED_BY_PRIMARY_KEY == set(UNIQUE_KEYS)


def test_two_opening_lots_without_receipt_item_can_coexist(conn, refs):
    """A unique key still allows several NULL values (business invariant 2)."""
    for n in ("U3", "U4"):
        row = build("InventoryBatch", n, refs)
        assert row["ReceiptItemID"] is None
        insert(conn, "InventoryBatch", row)  # must not raise
