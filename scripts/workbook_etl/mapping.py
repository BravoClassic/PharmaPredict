"""The worksheet-to-schema mapping of docs/ETL_SPEC.md (section 3), written as data.

Both the validator and the importer (DATA-03) read this, so the rules live in one place.
Widths and ranges are those of the target columns in db/schema.sql.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

TEXT, INT, MONEY, DATE, DATETIME = "text", "int", "money", "date", "datetime"

# Inventory units allowed by the CHECK ck_medication_uom (exact case).
UNITS_OF_MEASURE = ("TABLET", "CAPSULE", "PEN", "TUBE", "INHALER", "NEBULE", "BOTTLE")

# The codes seeded by the migration and the sign each one requires (TransactionType.Direction).
TRANSACTION_TYPES = {
    "OPENING_BALANCE": "POSITIVE",
    "RECEIPT": "POSITIVE",
    "ADJUSTMENT_POS": "POSITIVE",
    "DISPENSE": "NEGATIVE",
    "EXPIRATION": "NEGATIVE",
    "DAMAGE": "NEGATIVE",
    "ADJUSTMENT_NEG": "NEGATIVE",
}

STATE_PATTERN = r"[A-Za-z]{2}"


@dataclass(frozen=True)
class Col:
    """One workbook column and where it goes."""

    source: str  # column name in the workbook
    target: str  # column name in the database table
    kind: str  # TEXT, INT, MONEY, DATE or DATETIME
    required: bool = True  # the target column is NOT NULL
    max_len: Optional[int] = None  # text width of the target column
    gt: Optional[int] = None  # value must be greater than this
    ge: Optional[int] = None  # value must be at least this
    ne: Optional[int] = None  # value must differ from this
    domain: Optional[tuple] = None  # allowed values
    pattern: Optional[str] = None  # the whole text must match this regular expression


@dataclass(frozen=True)
class Sheet:
    name: str
    table: str  # main target table (Medication also feeds Manufacturer and PharmacyMedication)
    columns: tuple
    key: tuple  # primary key, as workbook column names

    @property
    def source_columns(self) -> list[str]:
        return [c.source for c in self.columns]

    def column(self, source: str) -> Col:
        return next(c for c in self.columns if c.source == source)


def _t(source, target=None, **kw):
    return Col(source, target or source, TEXT, **kw)


MANUFACTURER_MAX_LEN = 120  # Manufacturer.ManufacturerName

SHEETS = {s.name: s for s in [
    Sheet("Medication", "Medication", (
        _t("Medication_ID", "MedicationID", max_len=10),
        _t("NDC_Number", "NDCNumber", max_len=20),
        _t("Generic_Name", "GenericName", max_len=100),
        _t("Strength", max_len=40),
        _t("Dosage_Form", "DosageForm", max_len=40),
        _t("Manufacturer", "ManufacturerID", max_len=MANUFACTURER_MAX_LEN),
        _t("Inventory_UOM", "InventoryUOM", max_len=10, domain=UNITS_OF_MEASURE),
        Col("Package_Size", "PackageSize", INT, gt=0),
        _t("Package_Description", "PackageDescription", max_len=60),
        Col("Reorder_Point", "ReorderPoint", INT, ge=0),
        Col("Target_Days_On_Hand", "TargetDaysOnHand", INT, gt=0),
    ), key=("Medication_ID",)),
    Sheet("Pharmacy_Location", "Pharmacy", (
        _t("Location_ID", "PharmacyID", max_len=10),
        _t("Location_Name", "PharmacyName", max_len=140),
        _t("Location_Type", "PharmacyType", required=False, max_len=60),
        _t("City", required=False, max_len=80),
        _t("State", required=False, max_len=2, pattern=STATE_PATTERN),
        _t("ZIP_Code", "ZIPCode", required=False, max_len=10),
    ), key=("Location_ID",)),
    Sheet("Supplier", "Supplier", (
        _t("Supplier_ID", "SupplierID", max_len=10),
        _t("Supplier_Name", "SupplierName", max_len=140),
        _t("Contact_Name", "ContactName", required=False, max_len=120),
        _t("Phone", required=False, max_len=30),
        _t("Email", required=False, max_len=160),
        _t("City", required=False, max_len=80),
        _t("State", required=False, max_len=2, pattern=STATE_PATTERN),
        _t("Supplier_Type", "SupplierType", max_len=30),
        Col("Standard_Lead_Time_Days", "StandardLeadTimeDays", INT, gt=0),
    ), key=("Supplier_ID",)),
    Sheet("Employee", "Employee", (
        _t("Employee_ID", "EmployeeID", max_len=10),
        _t("First_Name", "FirstName", max_len=80),
        _t("Last_Name", "LastName", max_len=80),
        _t("Role", max_len=80),
    ), key=("Employee_ID",)),
    Sheet("Purchase_Order", "PurchaseOrder", (
        _t("Purchase_Order_ID", "PurchaseOrderID", max_len=12),
        _t("Supplier_ID", "SupplierID", max_len=10),
        Col("Order_Date", "OrderDate", DATE),
        Col("Expected_Date", "ExpectedDate", DATE, required=False),
        _t("Ordered_By_Employee_ID", "OrderedByEmployeeID", max_len=10),
    ), key=("Purchase_Order_ID",)),
    Sheet("Purchase_Order_Item", "PurchaseOrderItem", (
        _t("PO_Item_ID", "POItemID", max_len=14),
        _t("Purchase_Order_ID", "PurchaseOrderID", max_len=12),
        Col("Line_Number", "LineNumber", INT, gt=0),
        _t("Medication_ID", "MedicationID", max_len=10),
        Col("Packages_Ordered", "PackagesOrdered", INT, gt=0),
        Col("Package_Size", "PackageSize", INT, gt=0),
        Col("Unit_Cost", "UnitCost", MONEY, ge=0),
    ), key=("PO_Item_ID",)),
    Sheet("Receipt", "Receipt", (
        _t("Receipt_ID", "ReceiptID", max_len=12),
        _t("Purchase_Order_ID", "PurchaseOrderID", max_len=12),
        Col("Receipt_Timestamp", "ReceiptTimestamp", DATETIME),
        _t("Received_By_Employee_ID", "ReceivedByEmployeeID", max_len=10),
    ), key=("Receipt_ID",)),
    Sheet("Receipt_Item", "ReceiptItem", (
        _t("Receipt_Item_ID", "ReceiptItemID", max_len=14),
        _t("Receipt_ID", "ReceiptID", max_len=12),
        _t("PO_Item_ID", "POItemID", max_len=14),
        Col("Packages_Received", "PackagesReceived", INT, gt=0),
    ), key=("Receipt_Item_ID",)),
    Sheet("Inventory_Batch", "InventoryBatch", (
        _t("Batch_ID", "BatchID", max_len=12),
        _t("Medication_ID", "MedicationID", max_len=10),
        _t("Location_ID", "PharmacyID", max_len=10),
        _t("Supplier_ID", "SupplierID", max_len=10),
        _t("Receipt_Item_ID", "ReceiptItemID", required=False, max_len=14),
        _t("Lot_Number", "LotNumber", max_len=40),
        Col("Date_Received", "DateReceived", DATE),
        Col("Expiration_Date", "ExpirationDate", DATE),
        Col("Unit_Cost", "UnitCost", MONEY, ge=0),
    ), key=("Batch_ID",)),
    Sheet("Inventory_Transaction", "InventoryTransaction", (
        _t("Transaction_ID", "TransactionID", max_len=14),
        _t("Batch_ID", "BatchID", max_len=12),
        _t("Transaction_Type", "TransactionType", max_len=30, domain=tuple(TRANSACTION_TYPES)),
        Col("Quantity_Change", "QuantityChange", INT, ne=0),
        Col("Transaction_Timestamp", "TransactionTimestamp", DATETIME),
        _t("Rx_Number", "RxNumber", required=False, max_len=30),
        _t("Employee_ID", "EmployeeID", max_len=10),
    ), key=("Transaction_ID",)),
    Sheet("Scenario_Metadata", "ScenarioMetadata", (
        _t("Medication_ID", "MedicationID", max_len=10),
        _t("Scenario_Tag", "ScenarioTag", max_len=60),
        _t("Scenario_Description", "ScenarioDescription", max_len=300),
    ), key=("Medication_ID", "Scenario_Tag")),
]}

# Sheets that may have no rows (V-03).
MAY_BE_EMPTY = {"Scenario_Metadata"}

# (child sheet, child column, parent sheet, parent column). Empty values are not checked.
FOREIGN_KEYS = [
    ("Scenario_Metadata", "Medication_ID", "Medication", "Medication_ID"),
    ("Purchase_Order", "Supplier_ID", "Supplier", "Supplier_ID"),
    ("Purchase_Order", "Ordered_By_Employee_ID", "Employee", "Employee_ID"),
    ("Purchase_Order_Item", "Purchase_Order_ID", "Purchase_Order", "Purchase_Order_ID"),
    ("Purchase_Order_Item", "Medication_ID", "Medication", "Medication_ID"),
    ("Receipt", "Purchase_Order_ID", "Purchase_Order", "Purchase_Order_ID"),
    ("Receipt", "Received_By_Employee_ID", "Employee", "Employee_ID"),
    ("Receipt_Item", "Receipt_ID", "Receipt", "Receipt_ID"),
    ("Receipt_Item", "PO_Item_ID", "Purchase_Order_Item", "PO_Item_ID"),
    ("Inventory_Batch", "Medication_ID", "Medication", "Medication_ID"),
    ("Inventory_Batch", "Location_ID", "Pharmacy_Location", "Location_ID"),
    ("Inventory_Batch", "Supplier_ID", "Supplier", "Supplier_ID"),
    ("Inventory_Batch", "Receipt_Item_ID", "Receipt_Item", "Receipt_Item_ID"),
    ("Inventory_Transaction", "Batch_ID", "Inventory_Batch", "Batch_ID"),
    ("Inventory_Transaction", "Employee_ID", "Employee", "Employee_ID"),
]

# Order in which tables are loaded (docs/ETL_SPEC.md, section 2).
LOAD_ORDER = [
    "Manufacturer", "Medication", "Pharmacy", "PharmacyMedication", "Supplier", "Employee",
    "PurchaseOrder", "PurchaseOrderItem", "Receipt", "ReceiptItem", "InventoryBatch",
    "InventoryTransaction", "ScenarioMetadata",
]
