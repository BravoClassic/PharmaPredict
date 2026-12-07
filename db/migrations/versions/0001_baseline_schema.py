"""Baseline schema: tables, constraints, reference data, views and the movement trigger.

This is a frozen copy of db/schema.sql (logical model v1.0, see docs/LOGICAL_MODEL.md).
Do not edit it once it has been shared. Change the schema with a new migration, and update
db/schema.sql to match; tests/db/test_migrations.py keeps the two equal.

Statements are sent one by one, so the trigger needs no DELIMITER line. Creating the trigger
requires a server started with --log-bin-trust-function-creators=1 (see docs/LOCAL_SETUP.md).

Revision ID: 0001
Revises:
Create Date: 2026-12-05
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

UPGRADE_STATEMENTS = [
    r"""CREATE TABLE Manufacturer (
  ManufacturerID INT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT 'Surrogate key. [inferred]',
  ManufacturerName VARCHAR(120) NOT NULL COMMENT 'Manufacturer name. Source: Medication.Manufacturer (distinct values).',
  CONSTRAINT uq_manufacturer_name UNIQUE (ManufacturerName)
) ENGINE=InnoDB COMMENT='Drug manufacturers. [inferred] Normalized from the text column Medication.Manufacturer; not a sheet in the workbook.'""",
    r"""CREATE TABLE Medication (
  MedicationID VARCHAR(10) PRIMARY KEY COMMENT 'Medication identifier. Source: Medication.Medication_ID.',
  NDCNumber VARCHAR(20) NOT NULL COMMENT 'National Drug Code (synthetic placeholder in the fixture). Unique. Source: Medication.NDC_Number.',
  GenericName VARCHAR(100) NOT NULL COMMENT 'Generic drug name. Source: Medication.Generic_Name.',
  Strength VARCHAR(40) NOT NULL COMMENT 'Strength or concentration. Source: Medication.Strength.',
  DosageForm VARCHAR(40) NOT NULL COMMENT 'Dosage form, for example Tablet or Capsule. Source: Medication.Dosage_Form.',
  -- Derived: GenericName followed by Strength (max 100 + 1 + 40 characters).
  DisplayName VARCHAR(141) GENERATED ALWAYS AS (CONCAT(GenericName, ' ', Strength)) STORED COMMENT '[derived] GenericName followed by a space and Strength. Not stored in the workbook.',
  ManufacturerID INT UNSIGNED NOT NULL COMMENT 'Manufacturer of the drug. Resolved from Medication.Manufacturer.',
  -- Unit of every stock quantity of this drug (tablet, capsule, pen, ...).
  InventoryUOM VARCHAR(10) NOT NULL COMMENT 'Unit of measure of every stock quantity of this drug (TABLET, CAPSULE, PEN, TUBE, INHALER, NEBULE, BOTTLE). Source: Medication.Inventory_UOM.',
  -- Inventory units per purchasable package.
  PackageSize INT UNSIGNED NOT NULL COMMENT 'Inventory units per purchasable package. Source: Medication.Package_Size.',
  PackageDescription VARCHAR(60) NOT NULL COMMENT 'Human-readable package description, for example Bottle of 500 capsules. Source: Medication.Package_Description.',
  CONSTRAINT uq_medication_ndc UNIQUE (NDCNumber),
  CONSTRAINT ck_medication_package_size CHECK (PackageSize > 0),
  -- Closed list of inventory units, compared case-sensitively (invariant 6).
  CONSTRAINT ck_medication_uom CHECK (
    CAST(InventoryUOM AS BINARY) IN
      ('TABLET','CAPSULE','PEN','TUBE','INHALER','NEBULE','BOTTLE')),
  CONSTRAINT fk_medication_manufacturer
    FOREIGN KEY (ManufacturerID) REFERENCES Manufacturer(ManufacturerID)
) ENGINE=InnoDB COMMENT='Drug catalog, one row per medication. Source: sheet Medication.'""",
    r"""CREATE TABLE Pharmacy (
  PharmacyID VARCHAR(10) PRIMARY KEY COMMENT 'Pharmacy identifier. Source: Pharmacy_Location.Location_ID.',
  PharmacyName VARCHAR(140) NOT NULL COMMENT 'Pharmacy name. Source: Pharmacy_Location.Location_Name.',
  PharmacyType VARCHAR(60) COMMENT 'Kind of pharmacy, for example Retail Pharmacy. Source: Pharmacy_Location.Location_Type.',
  City VARCHAR(80) COMMENT 'City. Source: Pharmacy_Location.City.',
  State CHAR(2) COMMENT 'Two-letter state code. Source: Pharmacy_Location.State.',
  ZIPCode VARCHAR(10) COMMENT 'ZIP code stored as text. Source: Pharmacy_Location.ZIP_Code.'
) ENGINE=InnoDB COMMENT='Pharmacy locations. The workbook has a single site. Source: sheet Pharmacy_Location.'""",
    r"""CREATE TABLE PharmacyMedication (
  PharmacyID VARCHAR(10) NOT NULL COMMENT 'Pharmacy the policy applies to. [inferred] The source has one site (LOC001).',
  MedicationID VARCHAR(10) NOT NULL COMMENT 'Medication the policy applies to.',
  ReorderPoint INT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Units; reorder when on hand plus valid on-order is at or below this value. Source: Medication.Reorder_Point.',
  TargetDaysOnHand INT UNSIGNED NOT NULL COMMENT 'Order-up-to level in days of usage. Source: Medication.Target_Days_On_Hand.',
  PRIMARY KEY (PharmacyID, MedicationID),
  CONSTRAINT ck_pm_target_days CHECK (TargetDaysOnHand > 0),
  CONSTRAINT fk_pm_pharmacy
    FOREIGN KEY (PharmacyID) REFERENCES Pharmacy(PharmacyID),
  CONSTRAINT fk_pm_medication
    FOREIGN KEY (MedicationID) REFERENCES Medication(MedicationID)
) ENGINE=InnoDB COMMENT='Per-pharmacy stocking policy for each medication. [inferred] Split out of the Medication sheet, which holds a single policy because there is one site.'""",
    r"""CREATE TABLE Supplier (
  SupplierID VARCHAR(10) PRIMARY KEY COMMENT 'Supplier identifier. Source: Supplier.Supplier_ID.',
  SupplierName VARCHAR(140) NOT NULL COMMENT 'Supplier name. Source: Supplier.Supplier_Name.',
  ContactName VARCHAR(120) COMMENT 'Contact person. Source: Supplier.Contact_Name.',
  Phone VARCHAR(30) COMMENT 'Contact phone. Source: Supplier.Phone.',
  Email VARCHAR(160) COMMENT 'Contact email. Source: Supplier.Email.',
  City VARCHAR(80) COMMENT 'City. Source: Supplier.City.',
  State CHAR(2) COMMENT 'Two-letter state code. Source: Supplier.State.',
  SupplierType VARCHAR(30) NOT NULL COMMENT 'PRIMARY WHOLESALER or SECONDARY. Source: Supplier.Supplier_Type.',
  -- Quoted lead time in business days.
  StandardLeadTimeDays INT UNSIGNED NOT NULL COMMENT 'Quoted lead time in business days (Monday to Saturday). Source: Supplier.Standard_Lead_Time_Days.',
  CONSTRAINT ck_supplier_lead_days CHECK (StandardLeadTimeDays > 0)
) ENGINE=InnoDB COMMENT='Suppliers. Source: sheet Supplier.'""",
    r"""CREATE TABLE Employee (
  EmployeeID VARCHAR(10) PRIMARY KEY COMMENT 'Employee identifier. Source: Employee.Employee_ID.',
  FirstName VARCHAR(80) NOT NULL COMMENT 'First name. Source: Employee.First_Name.',
  LastName VARCHAR(80) NOT NULL COMMENT 'Last name or initial. Source: Employee.Last_Name.',
  Role VARCHAR(80) NOT NULL COMMENT 'Job role. Source: Employee.Role.'
) ENGINE=InnoDB COMMENT='Staff members who order, receive and move stock. Source: sheet Employee.'""",
    r"""CREATE TABLE PurchaseOrder (
  PurchaseOrderID VARCHAR(12) PRIMARY KEY COMMENT 'Purchase order identifier. Source: Purchase_Order.Purchase_Order_ID.',
  SupplierID VARCHAR(10) NOT NULL COMMENT 'Supplier the order is placed with. Source: Purchase_Order.Supplier_ID.',
  PharmacyID VARCHAR(10) NOT NULL COMMENT 'Ordering pharmacy. [inferred] Not in the source; every order belongs to the single site.',
  OrderedByEmployeeID VARCHAR(10) NOT NULL COMMENT 'Employee who placed the order. Source: Purchase_Order.Ordered_By_Employee_ID.',
  OrderDate DATE NOT NULL COMMENT 'Date the order was placed (close of business). Source: Purchase_Order.Order_Date.',
  ExpectedDate DATE COMMENT 'Order date plus the supplier lead time in business days. Source: Purchase_Order.Expected_Date.',
  CONSTRAINT ck_po_expected_date
    CHECK (ExpectedDate IS NULL OR ExpectedDate >= OrderDate),
  CONSTRAINT fk_po_supplier
    FOREIGN KEY (SupplierID) REFERENCES Supplier(SupplierID),
  CONSTRAINT fk_po_pharmacy
    FOREIGN KEY (PharmacyID) REFERENCES Pharmacy(PharmacyID),
  CONSTRAINT fk_po_employee
    FOREIGN KEY (OrderedByEmployeeID) REFERENCES Employee(EmployeeID)
) ENGINE=InnoDB COMMENT='Purchase orders, one per supplier per day. Status is derived from receipts, not stored. Source: sheet Purchase_Order.'""",
    r"""CREATE TABLE PurchaseOrderItem (
  POItemID VARCHAR(14) PRIMARY KEY COMMENT 'Order line identifier. Source: Purchase_Order_Item.PO_Item_ID.',
  PurchaseOrderID VARCHAR(12) NOT NULL COMMENT 'Order the line belongs to. Source: Purchase_Order_Item.Purchase_Order_ID.',
  LineNumber INT UNSIGNED NOT NULL COMMENT 'Line number within the order; unique per order. Source: Purchase_Order_Item.Line_Number.',
  MedicationID VARCHAR(10) NOT NULL COMMENT 'Medication ordered; appears once per order. Source: Purchase_Order_Item.Medication_ID.',
  -- Quantities are in packages; PackageSize is a snapshot taken at order time.
  PackagesOrdered INT UNSIGNED NOT NULL COMMENT 'Whole packages ordered. Source: Purchase_Order_Item.Packages_Ordered.',
  PackageSize INT UNSIGNED NOT NULL COMMENT 'Snapshot of the medication package size at order time (deliberate; package sizes can change). Source: Purchase_Order_Item.Package_Size.',
  -- Price per inventory unit.
  UnitCost DECIMAL(12,4) NOT NULL COMMENT 'Price per inventory unit, not per package. Source: Purchase_Order_Item.Unit_Cost.',
  CONSTRAINT uq_po_line UNIQUE (PurchaseOrderID, LineNumber),
  CONSTRAINT uq_po_medication UNIQUE (PurchaseOrderID, MedicationID),
  -- Target of the composite foreign key from ReceiptItem.
  CONSTRAINT uq_poi_item_order UNIQUE (POItemID, PurchaseOrderID),
  CONSTRAINT ck_poi_line_number CHECK (LineNumber > 0),
  CONSTRAINT ck_poi_packages CHECK (PackagesOrdered > 0),
  CONSTRAINT ck_poi_package_size CHECK (PackageSize > 0),
  CONSTRAINT ck_poi_unit_cost CHECK (UnitCost >= 0),
  CONSTRAINT fk_poi_order
    FOREIGN KEY (PurchaseOrderID) REFERENCES PurchaseOrder(PurchaseOrderID),
  CONSTRAINT fk_poi_medication
    FOREIGN KEY (MedicationID) REFERENCES Medication(MedicationID)
) ENGINE=InnoDB COMMENT='Order lines. Quantities are in packages. Source: sheet Purchase_Order_Item.'""",
    r"""CREATE TABLE Receipt (
  ReceiptID VARCHAR(12) PRIMARY KEY COMMENT 'Receipt identifier. Source: Receipt.Receipt_ID.',
  PurchaseOrderID VARCHAR(12) NOT NULL COMMENT 'Order that was delivered. Source: Receipt.Purchase_Order_ID.',
  ReceiptTimestamp DATETIME NOT NULL COMMENT 'Delivery date and time. Source: Receipt.Receipt_Timestamp.',
  ReceivedByEmployeeID VARCHAR(10) NOT NULL COMMENT 'Employee who received the delivery. Source: Receipt.Received_By_Employee_ID.',
  -- Target of the composite foreign key from ReceiptItem.
  CONSTRAINT uq_receipt_order UNIQUE (ReceiptID, PurchaseOrderID),
  CONSTRAINT fk_receipt_order
    FOREIGN KEY (PurchaseOrderID) REFERENCES PurchaseOrder(PurchaseOrderID),
  CONSTRAINT fk_receipt_employee
    FOREIGN KEY (ReceivedByEmployeeID) REFERENCES Employee(EmployeeID)
) ENGINE=InnoDB COMMENT='Deliveries of purchase orders. One order can have several receipts. Source: sheet Receipt.'""",
    r"""-- PurchaseOrderID repeats a fact that follows from the receipt. It is kept on purpose
-- (controlled redundancy): the two composite foreign keys guarantee that a received item
-- belongs to the same purchase order as both its receipt and its order line.
CREATE TABLE ReceiptItem (
  ReceiptItemID VARCHAR(14) PRIMARY KEY COMMENT 'Received line identifier. Source: Receipt_Item.Receipt_Item_ID.',
  ReceiptID VARCHAR(12) NOT NULL COMMENT 'Receipt the line belongs to. Source: Receipt_Item.Receipt_ID.',
  POItemID VARCHAR(14) NOT NULL COMMENT 'Order line that was received. Source: Receipt_Item.PO_Item_ID.',
  PurchaseOrderID VARCHAR(12) NOT NULL COMMENT '[inferred] Order of the receipt, repeated on purpose so composite foreign keys guarantee the receipt and the order line belong to the same order.',
  PackagesReceived INT UNSIGNED NOT NULL COMMENT 'Whole packages received. Source: Receipt_Item.Packages_Received.',
  CONSTRAINT ck_ri_packages CHECK (PackagesReceived > 0),
  CONSTRAINT fk_ri_receipt
    FOREIGN KEY (ReceiptID, PurchaseOrderID)
    REFERENCES Receipt(ReceiptID, PurchaseOrderID),
  CONSTRAINT fk_ri_po_item
    FOREIGN KEY (POItemID, PurchaseOrderID)
    REFERENCES PurchaseOrderItem(POItemID, PurchaseOrderID)
) ENGINE=InnoDB COMMENT='Received lines; each one creates exactly one inventory lot. Units received = PackagesReceived x the order line PackageSize. Source: sheet Receipt_Item.'""",
    r"""CREATE TABLE InventoryBatch (
  BatchID VARCHAR(12) PRIMARY KEY COMMENT 'Lot identifier. Source: Inventory_Batch.Batch_ID.',
  MedicationID VARCHAR(10) NOT NULL COMMENT 'Drug of the lot. Controlled redundancy: needed for opening lots; equals the order line drug for received lots. Source: Inventory_Batch.Medication_ID.',
  SupplierID VARCHAR(10) NOT NULL COMMENT 'Supplier of the lot. Controlled redundancy: opening lots have no purchase chain. Source: Inventory_Batch.Supplier_ID.',
  PharmacyID VARCHAR(10) NOT NULL COMMENT 'Pharmacy holding the lot. Source: Inventory_Batch.Location_ID.',
  -- NULL for opening lots (stock already on hand when the ledger began).
  ReceiptItemID VARCHAR(14) NULL COMMENT 'Received line that created the lot. NULL for opening lots (stock on hand when the ledger began). Source: Inventory_Batch.Receipt_Item_ID.',
  LotNumber VARCHAR(40) NOT NULL COMMENT 'Manufacturer lot number; unique. Source: Inventory_Batch.Lot_Number.',
  DateReceived DATE NOT NULL COMMENT 'Controlled redundancy: equals the receipt date for received lots; snapshot date for opening lots. Source: Inventory_Batch.Date_Received.',
  ExpirationDate DATE NOT NULL COMMENT 'Not dispensable on or after this date. Source: Inventory_Batch.Expiration_Date.',
  -- Cost per inventory unit.
  UnitCost DECIMAL(12,4) NOT NULL COMMENT 'Lot cost per inventory unit; equals the order line cost for received lots. Source: Inventory_Batch.Unit_Cost.',
  -- Derived from the receipt link, so the two can never disagree.
  SourceType ENUM('OPENING','RECEIPT')
    GENERATED ALWAYS AS (IF(ReceiptItemID IS NULL, 'OPENING', 'RECEIPT')) VIRTUAL COMMENT '[derived] OPENING when ReceiptItemID is null, otherwise RECEIPT. Not in the source.',
  CONSTRAINT uq_batch_lot UNIQUE (LotNumber),
  CONSTRAINT uq_batch_receipt_item UNIQUE (ReceiptItemID),
  CONSTRAINT ck_batch_expiry CHECK (ExpirationDate > DateReceived),
  CONSTRAINT ck_batch_cost CHECK (UnitCost >= 0),
  CONSTRAINT fk_batch_medication
    FOREIGN KEY (MedicationID) REFERENCES Medication(MedicationID),
  CONSTRAINT fk_batch_supplier
    FOREIGN KEY (SupplierID) REFERENCES Supplier(SupplierID),
  CONSTRAINT fk_batch_pharmacy
    FOREIGN KEY (PharmacyID) REFERENCES Pharmacy(PharmacyID),
  CONSTRAINT fk_batch_receipt_item
    FOREIGN KEY (ReceiptItemID) REFERENCES ReceiptItem(ReceiptItemID)
) ENGINE=InnoDB COMMENT='Inventory lots: one drug at one pharmacy. Opening lots have no receipt item. Source: sheet Inventory_Batch.'""",
    r"""CREATE TABLE TransactionType (
  TransactionType VARCHAR(30) PRIMARY KEY COMMENT 'Movement type code. Source: Inventory_Transaction.Transaction_Type (distinct values).',
  Direction ENUM('POSITIVE','NEGATIVE') NOT NULL COMMENT '[inferred] Required sign of QuantityChange for this type.',
  Description VARCHAR(180) NOT NULL COMMENT '[inferred] What the movement means.'
) ENGINE=InnoDB COMMENT='Catalog of ledger movement types and their sign. [inferred] The codes come from Inventory_Transaction.Transaction_Type; Direction and Description are defined by the model.'""",
    r"""-- Signed inventory ledger. The balance of a batch is the sum of its QuantityChange values,
-- expressed in the medication's inventory unit.
CREATE TABLE InventoryTransaction (
  TransactionID VARCHAR(14) PRIMARY KEY COMMENT 'Movement identifier, assigned in timestamp order. Source: Inventory_Transaction.Transaction_ID.',
  BatchID VARCHAR(12) NOT NULL COMMENT 'Lot the movement applies to. The drug is derived through the lot. Source: Inventory_Transaction.Batch_ID.',
  TransactionType VARCHAR(30) NOT NULL COMMENT 'Kind of movement. Source: Inventory_Transaction.Transaction_Type.',
  QuantityChange INT NOT NULL COMMENT 'Signed quantity in the drug inventory unit. Positive for OPENING_BALANCE, RECEIPT and ADJUSTMENT_POS; negative for the other types; never zero. Source: Inventory_Transaction.Quantity_Change.',
  TransactionTimestamp DATETIME NOT NULL COMMENT 'Event date and time; orders events within a day. Source: Inventory_Transaction.Transaction_Timestamp.',
  RxNumber VARCHAR(30) NULL COMMENT 'Prescription number. Only on DISPENSE rows; a fill spanning two lots has two rows with the same number. Source: Inventory_Transaction.Rx_Number.',
  EmployeeID VARCHAR(10) NOT NULL COMMENT 'Employee who performed the movement. Source: Inventory_Transaction.Employee_ID.',
  CONSTRAINT ck_inventory_txn_nonzero CHECK (QuantityChange <> 0),
  CONSTRAINT fk_txn_batch
    FOREIGN KEY (BatchID) REFERENCES InventoryBatch(BatchID),
  CONSTRAINT fk_txn_type
    FOREIGN KEY (TransactionType) REFERENCES TransactionType(TransactionType),
  CONSTRAINT fk_txn_employee
    FOREIGN KEY (EmployeeID) REFERENCES Employee(EmployeeID),
  INDEX ix_txn_batch_time (BatchID, TransactionTimestamp),
  INDEX ix_txn_type_time (TransactionType, TransactionTimestamp),
  INDEX ix_txn_rx (RxNumber)
) ENGINE=InnoDB COMMENT='Signed inventory ledger. The balance of a batch is the sum of its QuantityChange values. Append-only by design. Source: sheet Inventory_Transaction.'""",
    r"""CREATE TABLE ScenarioMetadata (
  MedicationID VARCHAR(10) NOT NULL COMMENT 'Medication the scenario is about. Source: Scenario_Metadata.Medication_ID.',
  ScenarioTag VARCHAR(60) NOT NULL COMMENT 'Scenario label; part of the key. Source: Scenario_Metadata.Scenario_Tag.',
  ScenarioDescription VARCHAR(300) NOT NULL COMMENT 'What the scenario demonstrates. Source: Scenario_Metadata.Scenario_Description.',
  PRIMARY KEY (MedicationID, ScenarioTag),
  CONSTRAINT fk_scenario_medication
    FOREIGN KEY (MedicationID) REFERENCES Medication(MedicationID)
) ENGINE=InnoDB COMMENT='Synthetic demo scenarios per medication. Test fixture, not operational stock. Source: sheet Scenario_Metadata.'""",
    r"""INSERT INTO TransactionType (TransactionType, Direction, Description) VALUES
  ('OPENING_BALANCE','POSITIVE','Opening stock loaded when the perpetual ledger begins'),
  ('RECEIPT','POSITIVE','Stock received against a purchase-order receipt'),
  ('DISPENSE','NEGATIVE','Medication dispensed against a prescription'),
  ('EXPIRATION','NEGATIVE','Expired stock removed from available inventory'),
  ('DAMAGE','NEGATIVE','Damaged stock removed from available inventory'),
  ('ADJUSTMENT_POS','POSITIVE','Positive verified inventory adjustment'),
  ('ADJUSTMENT_NEG','NEGATIVE','Negative verified inventory adjustment')""",
    r"""CREATE OR REPLACE VIEW vw_batch_balance AS
SELECT
  b.BatchID,
  b.MedicationID,
  b.PharmacyID,
  b.LotNumber,
  b.ExpirationDate,
  b.UnitCost,
  COALESCE(SUM(t.QuantityChange),0) AS QuantityOnHand,
  COALESCE(SUM(t.QuantityChange),0) * b.UnitCost AS InventoryValue
FROM InventoryBatch b
LEFT JOIN InventoryTransaction t ON t.BatchID = b.BatchID
GROUP BY
  b.BatchID,b.MedicationID,b.PharmacyID,b.LotNumber,b.ExpirationDate,b.UnitCost""",
    r"""CREATE OR REPLACE VIEW vw_inventory_summary AS
SELECT
  pm.PharmacyID,
  m.MedicationID,
  m.DisplayName,
  pm.ReorderPoint,
  pm.TargetDaysOnHand,
  COALESCE(SUM(bb.QuantityOnHand),0) AS QuantityOnHand,
  COALESCE(SUM(bb.InventoryValue),0) AS InventoryValue,
  MIN(CASE WHEN bb.QuantityOnHand > 0 THEN bb.ExpirationDate END) AS EarliestActiveExpiration
FROM PharmacyMedication pm
JOIN Medication m ON m.MedicationID = pm.MedicationID
LEFT JOIN vw_batch_balance bb
  ON bb.PharmacyID = pm.PharmacyID
 AND bb.MedicationID = pm.MedicationID
GROUP BY
  pm.PharmacyID,m.MedicationID,m.DisplayName,
  pm.ReorderPoint,pm.TargetDaysOnHand""",
    r"""-- The source fixture is historical (2015–2016). For repeatable demos and tests,
-- "now" is the latest transaction timestamp in the loaded fixture. A production
-- deployment can replace this view with CURRENT_TIMESTAMP().
CREATE OR REPLACE VIEW vw_reference_clock AS
SELECT COALESCE(MAX(TransactionTimestamp), CURRENT_TIMESTAMP()) AS AsOfTimestamp
FROM InventoryTransaction""",
    r"""CREATE OR REPLACE VIEW vw_fefo_eligible AS
SELECT
  bb.BatchID,
  bb.PharmacyID,
  bb.MedicationID,
  bb.LotNumber,
  bb.ExpirationDate,
  bb.QuantityOnHand
FROM vw_batch_balance bb
CROSS JOIN vw_reference_clock c
WHERE bb.QuantityOnHand > 0
  AND bb.ExpirationDate > DATE(c.AsOfTimestamp)""",
    r"""CREATE OR REPLACE VIEW vw_expiring_60d AS
SELECT e.*
FROM vw_fefo_eligible e
CROSS JOIN vw_reference_clock c
WHERE e.ExpirationDate <= DATE_ADD(DATE(c.AsOfTimestamp), INTERVAL 60 DAY)""",
    r"""CREATE OR REPLACE VIEW vw_po_status AS
SELECT
  po.PurchaseOrderID,
  poi.POItemID,
  poi.MedicationID,
  poi.PackagesOrdered,
  COALESCE(SUM(ri.PackagesReceived),0) AS PackagesReceived,
  CASE
    WHEN COALESCE(SUM(ri.PackagesReceived),0) = 0 THEN 'OPEN'
    WHEN COALESCE(SUM(ri.PackagesReceived),0) < poi.PackagesOrdered THEN 'PARTIAL'
    ELSE 'RECEIVED'
  END AS LineStatus
FROM PurchaseOrder po
JOIN PurchaseOrderItem poi ON poi.PurchaseOrderID = po.PurchaseOrderID
LEFT JOIN ReceiptItem ri ON ri.POItemID = poi.POItemID
GROUP BY
  po.PurchaseOrderID,poi.POItemID,poi.MedicationID,poi.PackagesOrdered""",
    r"""CREATE OR REPLACE VIEW vw_units_on_order AS
SELECT
  po.PharmacyID,
  poi.MedicationID,
  SUM(
    GREATEST(poi.PackagesOrdered - COALESCE(r.PackagesReceived,0),0)
    * poi.PackageSize
  ) AS UnitsOnOrder
FROM PurchaseOrder po
JOIN PurchaseOrderItem poi ON poi.PurchaseOrderID = po.PurchaseOrderID
LEFT JOIN (
  SELECT POItemID, SUM(PackagesReceived) AS PackagesReceived
  FROM ReceiptItem
  GROUP BY POItemID
) r ON r.POItemID = poi.POItemID
GROUP BY po.PharmacyID,poi.MedicationID""",
    r"""CREATE OR REPLACE VIEW vw_low_stock AS
SELECT
  s.*,
  COALESCE(o.UnitsOnOrder,0) AS UnitsOnOrder
FROM vw_inventory_summary s
LEFT JOIN vw_units_on_order o
  ON o.PharmacyID = s.PharmacyID
 AND o.MedicationID = s.MedicationID
WHERE s.QuantityOnHand <= s.ReorderPoint""",
    r"""CREATE TRIGGER trg_inventory_transaction_validate
BEFORE INSERT ON InventoryTransaction
FOR EACH ROW
BEGIN
  DECLARE v_expiration DATE;
  DECLARE v_direction VARCHAR(10);
  DECLARE v_balance BIGINT;

  SELECT ExpirationDate
    INTO v_expiration
  FROM InventoryBatch
  WHERE BatchID = NEW.BatchID;

  SELECT Direction
    INTO v_direction
  FROM TransactionType
  WHERE TransactionType = NEW.TransactionType;

  IF v_direction = 'POSITIVE' AND NEW.QuantityChange <= 0 THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'Positive transaction type requires positive QuantityChange';
  END IF;

  IF v_direction = 'NEGATIVE' AND NEW.QuantityChange >= 0 THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'Negative transaction type requires negative QuantityChange';
  END IF;

  IF NEW.TransactionType = 'DISPENSE'
     AND DATE(NEW.TransactionTimestamp) >= v_expiration THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'Cannot dispense expired stock';
  END IF;

  IF NEW.TransactionType = 'DISPENSE' AND NEW.RxNumber IS NULL THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'Dispense transaction requires RxNumber';
  END IF;

  SELECT COALESCE(SUM(QuantityChange),0)
    INTO v_balance
  FROM InventoryTransaction
  WHERE BatchID = NEW.BatchID;

  IF v_balance + NEW.QuantityChange < 0 THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'Inventory movement would create a negative batch balance';
  END IF;
END""",
]

DOWNGRADE_STATEMENTS = [
    "DROP TRIGGER IF EXISTS trg_inventory_transaction_validate",
    "DROP VIEW IF EXISTS vw_low_stock",
    "DROP VIEW IF EXISTS vw_units_on_order",
    "DROP VIEW IF EXISTS vw_po_status",
    "DROP VIEW IF EXISTS vw_expiring_60d",
    "DROP VIEW IF EXISTS vw_fefo_eligible",
    "DROP VIEW IF EXISTS vw_reference_clock",
    "DROP VIEW IF EXISTS vw_inventory_summary",
    "DROP VIEW IF EXISTS vw_batch_balance",
    "DROP TABLE IF EXISTS ScenarioMetadata",
    "DROP TABLE IF EXISTS InventoryTransaction",
    "DROP TABLE IF EXISTS TransactionType",
    "DROP TABLE IF EXISTS InventoryBatch",
    "DROP TABLE IF EXISTS ReceiptItem",
    "DROP TABLE IF EXISTS Receipt",
    "DROP TABLE IF EXISTS PurchaseOrderItem",
    "DROP TABLE IF EXISTS PurchaseOrder",
    "DROP TABLE IF EXISTS Employee",
    "DROP TABLE IF EXISTS Supplier",
    "DROP TABLE IF EXISTS PharmacyMedication",
    "DROP TABLE IF EXISTS Pharmacy",
    "DROP TABLE IF EXISTS Medication",
    "DROP TABLE IF EXISTS Manufacturer",
]


def _run(statements) -> None:
    connection = op.get_bind()
    for statement in statements:
        # exec_driver_sql sends the text as it is (no :name or % parsing).
        connection.exec_driver_sql(statement)


def upgrade() -> None:
    _run(UPGRADE_STATEMENTS)


def downgrade() -> None:
    _run(DOWNGRADE_STATEMENTS)
