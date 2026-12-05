"""CHECK constraints: values that break a rule are rejected."""
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from db_support import (
    CHECK_FAILS, CHECK_NAMES, TRIGGER_SIGNAL, build, error_code, error_message, insert,
)

# (constraint, table, changes that break it)
CHECK_CASES = [
    ("ck_medication_package_size", "Medication", {"PackageSize": 0}),
    ("ck_medication_uom", "Medication", {"InventoryUOM": "TABLETS"}),
    ("ck_medication_uom", "Medication", {"InventoryUOM": "tablet"}),
    ("ck_pm_target_days", "PharmacyMedication", {"TargetDaysOnHand": 0}),
    ("ck_supplier_lead_days", "Supplier", {"StandardLeadTimeDays": 0}),
    ("ck_po_expected_date", "PurchaseOrder", {"ExpectedDate": date(2015, 11, 1)}),
    ("ck_poi_line_number", "PurchaseOrderItem", {"LineNumber": 0}),
    ("ck_poi_packages", "PurchaseOrderItem", {"PackagesOrdered": 0}),
    ("ck_poi_package_size", "PurchaseOrderItem", {"PackageSize": 0}),
    ("ck_poi_unit_cost", "PurchaseOrderItem", {"UnitCost": -1}),
    ("ck_ri_packages", "ReceiptItem", {"PackagesReceived": 0}),
    ("ck_batch_expiry", "InventoryBatch", {"ExpirationDate": date(2015, 10, 19)}),
    ("ck_batch_cost", "InventoryBatch", {"UnitCost": -1}),
]
CASE_IDS = [f"{name}-{list(changes.values())[0]}" for name, _, changes in CHECK_CASES]


def test_the_database_has_exactly_the_expected_checks(conn):
    found = conn.execute(text(
        "SELECT constraint_name FROM information_schema.table_constraints "
        "WHERE table_schema = DATABASE() AND constraint_type = 'CHECK'"
    )).scalars().all()
    assert set(found) == CHECK_NAMES


@pytest.mark.parametrize("constraint,table,changes", CHECK_CASES, ids=CASE_IDS)
def test_invalid_value_is_rejected(conn, refs, constraint, table, changes):
    row = {**build(table, "K1", refs), **changes}
    if table == "PurchaseOrderItem":
        row["MedicationID"] = refs["med3"]  # keep the order-line keys free

    with pytest.raises(DBAPIError) as info:
        insert(conn, table, row)

    assert error_code(info.value) == CHECK_FAILS
    assert constraint in error_message(info.value)


def test_zero_quantity_movement_is_rejected(conn, refs):
    """ck_inventory_txn_nonzero. The movement trigger runs first and rejects a zero
    quantity for every transaction type, so either message is accepted here."""
    row = {**build("InventoryTransaction", "K2", refs), "QuantityChange": 0}

    with pytest.raises(DBAPIError) as info:
        insert(conn, "InventoryTransaction", row)

    assert error_code(info.value) in (CHECK_FAILS, TRIGGER_SIGNAL)


def test_every_check_is_covered_by_a_test():
    covered = {name for name, _, _ in CHECK_CASES} | {"ck_inventory_txn_nonzero"}
    assert covered == CHECK_NAMES


@pytest.mark.parametrize("unit", ["TABLET", "CAPSULE", "PEN", "TUBE", "INHALER", "NEBULE", "BOTTLE"])
def test_every_allowed_unit_is_accepted(conn, refs, unit):
    row = {**build("Medication", "K3", refs), "InventoryUOM": unit}
    insert(conn, "Medication", row)  # must not raise
