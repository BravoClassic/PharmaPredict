"""Shared helpers for the database constraint tests.

Every test runs inside a transaction that is rolled back, so the database is left
unchanged. All test rows use identifiers that start with ``Z`` so they are easy to spot.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from sqlalchemy import text

# MySQL error codes used by the assertions.
DUPLICATE_KEY = 1062
NULL_NOT_ALLOWED = 1048
FOREIGN_KEY_FAILS = 1452
CHECK_FAILS = 3819
GENERATED_NOT_WRITABLE = 3105
TRIGGER_SIGNAL = 1644

# Larger than any real surrogate key; fits INT UNSIGNED.
MISSING_INT = 4_000_000_000
MISSING_TEXT = "ZMISSING"

# Parents first, so a table can always be loaded after the tables it references.
TABLES = [
    "Manufacturer",
    "Medication",
    "Pharmacy",
    "PharmacyMedication",
    "Supplier",
    "Employee",
    "PurchaseOrder",
    "PurchaseOrderItem",
    "Receipt",
    "ReceiptItem",
    "InventoryBatch",
    "TransactionType",
    "InventoryTransaction",
    "ScenarioMetadata",
]

PRIMARY_KEYS = {
    "Manufacturer": ["ManufacturerID"],
    "Medication": ["MedicationID"],
    "Pharmacy": ["PharmacyID"],
    "PharmacyMedication": ["PharmacyID", "MedicationID"],
    "Supplier": ["SupplierID"],
    "Employee": ["EmployeeID"],
    "PurchaseOrder": ["PurchaseOrderID"],
    "PurchaseOrderItem": ["POItemID"],
    "Receipt": ["ReceiptID"],
    "ReceiptItem": ["ReceiptItemID"],
    "InventoryBatch": ["BatchID"],
    "TransactionType": ["TransactionType"],
    "InventoryTransaction": ["TransactionID"],
    "ScenarioMetadata": ["MedicationID", "ScenarioTag"],
}

# (constraint name, child table, the column that is pointed at a missing parent).
FOREIGN_KEYS = [
    ("fk_medication_manufacturer", "Medication", "ManufacturerID"),
    ("fk_pm_pharmacy", "PharmacyMedication", "PharmacyID"),
    ("fk_pm_medication", "PharmacyMedication", "MedicationID"),
    ("fk_po_supplier", "PurchaseOrder", "SupplierID"),
    ("fk_po_pharmacy", "PurchaseOrder", "PharmacyID"),
    ("fk_po_employee", "PurchaseOrder", "OrderedByEmployeeID"),
    ("fk_poi_order", "PurchaseOrderItem", "PurchaseOrderID"),
    ("fk_poi_medication", "PurchaseOrderItem", "MedicationID"),
    ("fk_receipt_order", "Receipt", "PurchaseOrderID"),
    ("fk_receipt_employee", "Receipt", "ReceivedByEmployeeID"),
    ("fk_ri_receipt", "ReceiptItem", "ReceiptID"),
    ("fk_ri_po_item", "ReceiptItem", "POItemID"),
    ("fk_batch_medication", "InventoryBatch", "MedicationID"),
    ("fk_batch_supplier", "InventoryBatch", "SupplierID"),
    ("fk_batch_pharmacy", "InventoryBatch", "PharmacyID"),
    ("fk_batch_receipt_item", "InventoryBatch", "ReceiptItemID"),
    ("fk_txn_batch", "InventoryTransaction", "BatchID"),
    ("fk_txn_type", "InventoryTransaction", "TransactionType"),
    ("fk_txn_employee", "InventoryTransaction", "EmployeeID"),
    ("fk_scenario_medication", "ScenarioMetadata", "MedicationID"),
]

# Unique keys that are not the primary key.
UNIQUE_KEYS = {
    "uq_manufacturer_name": ("Manufacturer", ["ManufacturerName"]),
    "uq_medication_ndc": ("Medication", ["NDCNumber"]),
    "uq_po_line": ("PurchaseOrderItem", ["PurchaseOrderID", "LineNumber"]),
    "uq_po_medication": ("PurchaseOrderItem", ["PurchaseOrderID", "MedicationID"]),
    "uq_poi_item_order": ("PurchaseOrderItem", ["POItemID", "PurchaseOrderID"]),
    "uq_receipt_order": ("Receipt", ["ReceiptID", "PurchaseOrderID"]),
    "uq_batch_lot": ("InventoryBatch", ["LotNumber"]),
    "uq_batch_receipt_item": ("InventoryBatch", ["ReceiptItemID"]),
}

# Columns that may be empty. Every other column must have a value. Generated columns are
# listed because MySQL reports them as nullable even though they cannot be written.
OPTIONAL_COLUMNS = {
    ("InventoryBatch", "ReceiptItemID"),  # null for opening lots
    ("InventoryBatch", "SourceType"),  # generated
    ("InventoryTransaction", "RxNumber"),  # only on dispenses
    ("Medication", "DisplayName"),  # generated
    ("Pharmacy", "City"),
    ("Pharmacy", "PharmacyType"),
    ("Pharmacy", "State"),
    ("Pharmacy", "ZIPCode"),
    ("PurchaseOrder", "ExpectedDate"),
    ("Supplier", "City"),
    ("Supplier", "ContactName"),
    ("Supplier", "Email"),
    ("Supplier", "Phone"),
    ("Supplier", "State"),
}

CHECK_NAMES = {
    "ck_medication_package_size",
    "ck_medication_uom",
    "ck_pm_target_days",
    "ck_supplier_lead_days",
    "ck_po_expected_date",
    "ck_poi_line_number",
    "ck_poi_packages",
    "ck_poi_package_size",
    "ck_poi_unit_cost",
    "ck_ri_packages",
    "ck_batch_expiry",
    "ck_batch_cost",
    "ck_inventory_txn_nonzero",
}

# Identifier prefixes; the suffix is the "n" given to build().
_PREFIX = {
    "Medication": "ZM",
    "Pharmacy": "ZP",
    "Supplier": "ZS",
    "Employee": "ZE",
    "PurchaseOrder": "ZO",
    "PurchaseOrderItem": "ZI",
    "Receipt": "ZR",
    "ReceiptItem": "ZC",
    "InventoryBatch": "ZB",
    "InventoryTransaction": "ZT",
}

SEED = "S"  # suffix used by the seed rows


def seed_refs(mfr_id: int) -> dict:
    """Identifiers of the seed rows (see seed())."""
    return {
        "mfr": mfr_id,
        "med": f"ZM{SEED}",
        "med2": f"ZM{SEED}2",
        "med3": f"ZM{SEED}3",
        "ph": f"ZP{SEED}",
        "sup": f"ZS{SEED}",
        "emp": f"ZE{SEED}",
        "po": f"ZO{SEED}",
        "poi": f"ZI{SEED}",
        "rcv": f"ZR{SEED}",
        "rci": f"ZC{SEED}",
        "bat": f"ZB{SEED}",
    }


def build(table: str, n: str, refs: dict) -> dict:
    """A valid new row for ``table``. ``n`` makes its keys unique.

    The row does not collide with the seed rows, so several rows with different ``n``
    can be inserted together.
    """
    p = _PREFIX.get(table, "")
    builders = {
        "Manufacturer": lambda: {"ManufacturerName": f"ZT Maker {n}"},
        "Medication": lambda: {
            "MedicationID": f"{p}{n}",
            "NDCNumber": f"ZT-NDC-{n}",
            "GenericName": f"Drug {n}",
            "Strength": "5 mg",
            "DosageForm": "Tablet",
            "ManufacturerID": refs["mfr"],
            "InventoryUOM": "TABLET",
            "PackageSize": 10,
            "PackageDescription": "Box of 10",
        },
        "Pharmacy": lambda: {"PharmacyID": f"{p}{n}", "PharmacyName": f"Pharmacy {n}"},
        "PharmacyMedication": lambda: {
            "PharmacyID": refs["ph"],
            "MedicationID": refs["med2"],
            "ReorderPoint": 5,
            "TargetDaysOnHand": 30,
        },
        "Supplier": lambda: {
            "SupplierID": f"{p}{n}",
            "SupplierName": f"Supplier {n}",
            "SupplierType": "SECONDARY",
            "StandardLeadTimeDays": 2,
        },
        "Employee": lambda: {
            "EmployeeID": f"{p}{n}",
            "FirstName": "Test",
            "LastName": n,
            "Role": "Pharmacist",
        },
        "PurchaseOrder": lambda: {
            "PurchaseOrderID": f"{p}{n}",
            "SupplierID": refs["sup"],
            "PharmacyID": refs["ph"],
            "OrderedByEmployeeID": refs["emp"],
            "OrderDate": date(2015, 11, 3),
            "ExpectedDate": date(2015, 11, 4),
        },
        "PurchaseOrderItem": lambda: {
            "POItemID": f"{p}{n}",
            "PurchaseOrderID": refs["po"],
            "LineNumber": 2,
            "MedicationID": refs["med2"],
            "PackagesOrdered": 10,
            "PackageSize": 10,
            "UnitCost": 1.25,
        },
        "Receipt": lambda: {
            "ReceiptID": f"{p}{n}",
            "PurchaseOrderID": refs["po"],
            "ReceiptTimestamp": datetime(2015, 11, 4, 10, 20),
            "ReceivedByEmployeeID": refs["emp"],
        },
        "ReceiptItem": lambda: {
            "ReceiptItemID": f"{p}{n}",
            "ReceiptID": refs["rcv"],
            "POItemID": refs["poi"],
            "PurchaseOrderID": refs["po"],
            "PackagesReceived": 1,
        },
        "InventoryBatch": lambda: {
            "BatchID": f"{p}{n}",
            "MedicationID": refs["med"],
            "SupplierID": refs["sup"],
            "PharmacyID": refs["ph"],
            "ReceiptItemID": None,
            "LotNumber": f"ZLOT{n}",
            "DateReceived": date(2015, 10, 19),
            "ExpirationDate": date(2017, 1, 1),
            "UnitCost": 0.05,
        },
        "TransactionType": lambda: {
            "TransactionType": f"ZTYPE{n}",
            "Direction": "POSITIVE",
            "Description": "Test movement type",
        },
        "InventoryTransaction": lambda: {
            "TransactionID": f"{p}{n}",
            "BatchID": refs["bat"],
            "TransactionType": "ADJUSTMENT_POS",
            "QuantityChange": 5,
            "TransactionTimestamp": datetime(2015, 11, 1, 9, 0),
            "RxNumber": None,
            "EmployeeID": refs["emp"],
        },
        "ScenarioMetadata": lambda: {
            "MedicationID": refs["med2"],
            "ScenarioTag": f"ZTAG{n}",
            "ScenarioDescription": "Test scenario",
        },
    }
    return builders[table]()


def received_lot_values(refs: dict) -> dict:
    """Values that make a lot match the purchase chain of the seed receipt item (rule D-17)."""
    return {"ReceiptItemID": refs["rci"], "MedicationID": refs["med"], "SupplierID": refs["sup"],
            "DateReceived": date(2015, 11, 4), "UnitCost": 1.25}


def insert(conn, table: str, row: dict) -> dict:
    """Insert ``row`` and return it, with the generated key filled in when there is one."""
    columns = ", ".join(row)
    values = ", ".join(f":{c}" for c in row)
    result = conn.execute(text(f"INSERT INTO {table} ({columns}) VALUES ({values})"), row)
    out = dict(row)
    if table == "Manufacturer" and "ManufacturerID" not in out:
        out["ManufacturerID"] = result.lastrowid
    return out


def seed(conn) -> dict:
    """Insert one small, valid data set and return the identifiers of its rows."""
    mfr = insert(conn, "Manufacturer", build("Manufacturer", SEED, {}))["ManufacturerID"]
    refs = seed_refs(mfr)
    for n in (SEED, f"{SEED}2", f"{SEED}3"):
        insert(conn, "Medication", build("Medication", n, refs))
    insert(conn, "Pharmacy", build("Pharmacy", SEED, refs))
    insert(conn, "PharmacyMedication", {**build("PharmacyMedication", SEED, refs), "MedicationID": refs["med"]})
    insert(conn, "Supplier", build("Supplier", SEED, refs))
    insert(conn, "Employee", build("Employee", SEED, refs))
    insert(conn, "PurchaseOrder", build("PurchaseOrder", SEED, refs))
    insert(conn, "PurchaseOrderItem", {
        **build("PurchaseOrderItem", SEED, refs), "LineNumber": 1, "MedicationID": refs["med"],
    })
    insert(conn, "Receipt", build("Receipt", SEED, refs))
    insert(conn, "ReceiptItem", build("ReceiptItem", SEED, refs))
    insert(conn, "InventoryBatch", build("InventoryBatch", SEED, refs))
    insert(conn, "InventoryTransaction", {
        **build("InventoryTransaction", SEED, refs),
        "TransactionType": "OPENING_BALANCE",
        "QuantityChange": 100,
    })
    insert(conn, "ScenarioMetadata", {
        **build("ScenarioMetadata", SEED, refs), "MedicationID": refs["med"],
    })
    return refs


def error_code(exc) -> int:
    return exc.orig.args[0]


def error_message(exc) -> str:
    return str(exc.orig.args[1])


def alembic_config(url):
    """An Alembic configuration that targets the database at ``url`` whatever the working directory."""
    from pathlib import Path

    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "db" / "migrations"))
    config.set_main_option("sqlalchemy.url", url.render_as_string(hide_password=False).replace("%", "%%"))
    return config


def split_sql_script(script: str) -> list[str]:
    """Split a SQL script into statements, understanding the mysql client's DELIMITER lines."""
    delimiter, buffer, statements = ";", [], []

    def code(lines):
        return "\n".join(l for l in lines if not l.strip().startswith("--")).rstrip()

    for line in script.split("\n"):
        match = re.match(r"DELIMITER\s+(\S+)\s*$", line.strip())
        if match and not code(buffer).strip():
            delimiter = match.group(1)
            continue
        buffer.append(line)
        if code(buffer).endswith(delimiter):
            statements.append("\n".join(buffer).rstrip()[: -len(delimiter)].rstrip())
            buffer = []
    if code(buffer).strip():
        raise ValueError("the script ends in the middle of a statement")
    return statements
