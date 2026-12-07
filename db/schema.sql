-- PharmaPredict physical schema
-- CISC 520 / MySQL 8.4
-- Implements logical model v1.0 (docs/LOGICAL_MODEL.md).
-- Operational balances are derived from signed inventory movements.
--
-- This file is the readable reference for the whole schema. The supported way to create it is
-- the Alembic migration (alembic upgrade head); tests/db/test_migrations.py keeps the two equal.
-- When you change one, change the other (see docs/LOCAL_SETUP.md).

CREATE DATABASE IF NOT EXISTS pharmapredict
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;
USE pharmapredict;

-- Make string literals (for example in generated columns) utf8mb4 whatever the client default is.
SET NAMES utf8mb4;

CREATE TABLE Manufacturer (
  ManufacturerID INT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT 'Surrogate key. [inferred]',
  ManufacturerName VARCHAR(120) NOT NULL COMMENT 'Manufacturer name. Source: Medication.Manufacturer (distinct values).',
  CONSTRAINT uq_manufacturer_name UNIQUE (ManufacturerName)
) ENGINE=InnoDB COMMENT='Drug manufacturers. [inferred] Normalized from the text column Medication.Manufacturer; not a sheet in the workbook.';

CREATE TABLE Medication (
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
) ENGINE=InnoDB COMMENT='Drug catalog, one row per medication. Source: sheet Medication.';

CREATE TABLE Pharmacy (
  PharmacyID VARCHAR(10) PRIMARY KEY COMMENT 'Pharmacy identifier. Source: Pharmacy_Location.Location_ID.',
  PharmacyName VARCHAR(140) NOT NULL COMMENT 'Pharmacy name. Source: Pharmacy_Location.Location_Name.',
  PharmacyType VARCHAR(60) COMMENT 'Kind of pharmacy, for example Retail Pharmacy. Source: Pharmacy_Location.Location_Type.',
  City VARCHAR(80) COMMENT 'City. Source: Pharmacy_Location.City.',
  State CHAR(2) COMMENT 'Two-letter state code. Source: Pharmacy_Location.State.',
  ZIPCode VARCHAR(10) COMMENT 'ZIP code stored as text. Source: Pharmacy_Location.ZIP_Code.'
) ENGINE=InnoDB COMMENT='Pharmacy locations. The workbook has a single site. Source: sheet Pharmacy_Location.';

CREATE TABLE PharmacyMedication (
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
) ENGINE=InnoDB COMMENT='Per-pharmacy stocking policy for each medication. [inferred] Split out of the Medication sheet, which holds a single policy because there is one site.';

CREATE TABLE Supplier (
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
) ENGINE=InnoDB COMMENT='Suppliers. Source: sheet Supplier.';

CREATE TABLE Employee (
  EmployeeID VARCHAR(10) PRIMARY KEY COMMENT 'Employee identifier. Source: Employee.Employee_ID.',
  FirstName VARCHAR(80) NOT NULL COMMENT 'First name. Source: Employee.First_Name.',
  LastName VARCHAR(80) NOT NULL COMMENT 'Last name or initial. Source: Employee.Last_Name.',
  Role VARCHAR(80) NOT NULL COMMENT 'Job role. Source: Employee.Role.'
) ENGINE=InnoDB COMMENT='Staff members who order, receive and move stock. Source: sheet Employee.';

CREATE TABLE PurchaseOrder (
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
) ENGINE=InnoDB COMMENT='Purchase orders, one per supplier per day. Status is derived from receipts, not stored. Source: sheet Purchase_Order.';

CREATE TABLE PurchaseOrderItem (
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
) ENGINE=InnoDB COMMENT='Order lines. Quantities are in packages. Source: sheet Purchase_Order_Item.';

CREATE TABLE Receipt (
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
) ENGINE=InnoDB COMMENT='Deliveries of purchase orders. One order can have several receipts. Source: sheet Receipt.';

-- PurchaseOrderID repeats a fact that follows from the receipt. It is kept on purpose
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
) ENGINE=InnoDB COMMENT='Received lines; each one creates exactly one inventory lot. Units received = PackagesReceived x the order line PackageSize. Source: sheet Receipt_Item.';

CREATE TABLE InventoryBatch (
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
) ENGINE=InnoDB COMMENT='Inventory lots: one drug at one pharmacy. Opening lots have no receipt item. Source: sheet Inventory_Batch.';

CREATE TABLE TransactionType (
  TransactionType VARCHAR(30) PRIMARY KEY COMMENT 'Movement type code. Source: Inventory_Transaction.Transaction_Type (distinct values).',
  Direction ENUM('POSITIVE','NEGATIVE') NOT NULL COMMENT '[inferred] Required sign of QuantityChange for this type.',
  Description VARCHAR(180) NOT NULL COMMENT '[inferred] What the movement means.'
) ENGINE=InnoDB COMMENT='Catalog of ledger movement types and their sign. [inferred] The codes come from Inventory_Transaction.Transaction_Type; Direction and Description are defined by the model.';

-- Signed inventory ledger. The balance of a batch is the sum of its QuantityChange values,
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
  -- Includes QuantityChange so the balance of a lot is read from the index alone (DB-08).
  INDEX ix_txn_batch_time_qty (BatchID, TransactionTimestamp, QuantityChange),
  INDEX ix_txn_time (TransactionTimestamp),
  INDEX ix_txn_type_time (TransactionType, TransactionTimestamp),
  INDEX ix_txn_rx (RxNumber)
) ENGINE=InnoDB COMMENT='Signed inventory ledger. The balance of a batch is the sum of its QuantityChange values. Append-only by design. Source: sheet Inventory_Transaction.';

CREATE TABLE ScenarioMetadata (
  MedicationID VARCHAR(10) NOT NULL COMMENT 'Medication the scenario is about. Source: Scenario_Metadata.Medication_ID.',
  ScenarioTag VARCHAR(60) NOT NULL COMMENT 'Scenario label; part of the key. Source: Scenario_Metadata.Scenario_Tag.',
  ScenarioDescription VARCHAR(300) NOT NULL COMMENT 'What the scenario demonstrates. Source: Scenario_Metadata.Scenario_Description.',
  PRIMARY KEY (MedicationID, ScenarioTag),
  CONSTRAINT fk_scenario_medication
    FOREIGN KEY (MedicationID) REFERENCES Medication(MedicationID)
) ENGINE=InnoDB COMMENT='Synthetic demo scenarios per medication. Test fixture, not operational stock. Source: sheet Scenario_Metadata.';

INSERT INTO TransactionType (TransactionType, Direction, Description) VALUES
  ('OPENING_BALANCE','POSITIVE','Opening stock loaded when the perpetual ledger begins'),
  ('RECEIPT','POSITIVE','Stock received against a purchase-order receipt'),
  ('DISPENSE','NEGATIVE','Medication dispensed against a prescription'),
  ('EXPIRATION','NEGATIVE','Expired stock removed from available inventory'),
  ('DAMAGE','NEGATIVE','Damaged stock removed from available inventory'),
  ('ADJUSTMENT_POS','POSITIVE','Positive verified inventory adjustment'),
  ('ADJUSTMENT_NEG','NEGATIVE','Negative verified inventory adjustment')
AS new_row
ON DUPLICATE KEY UPDATE
  Direction = new_row.Direction,
  Description = new_row.Description;

CREATE OR REPLACE VIEW vw_batch_balance AS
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
  b.BatchID,b.MedicationID,b.PharmacyID,b.LotNumber,b.ExpirationDate,b.UnitCost;

-- The source fixture is historical (2015–2016). For repeatable demos and tests,
-- "now" is the latest transaction timestamp in the loaded fixture. A production
-- deployment can replace this view with CURRENT_TIMESTAMP().
CREATE OR REPLACE VIEW vw_reference_clock AS
SELECT COALESCE(MAX(TransactionTimestamp), CURRENT_TIMESTAMP()) AS AsOfTimestamp
FROM InventoryTransaction;

CREATE OR REPLACE VIEW vw_inventory_summary AS
SELECT
  pm.PharmacyID,
  m.MedicationID,
  m.DisplayName,
  pm.ReorderPoint,
  pm.TargetDaysOnHand,
  COALESCE(SUM(bb.QuantityOnHand),0) AS QuantityOnHand,
  COALESCE(SUM(bb.InventoryValue),0) AS InventoryValue,
  -- Earliest expiration among the lots that can still be dispensed (not expired, with stock).
  MIN(CASE WHEN bb.QuantityOnHand > 0 AND bb.ExpirationDate > DATE(c.AsOfTimestamp)
           THEN bb.ExpirationDate END) AS EarliestActiveExpiration,
  -- QuantityOnHand = UsableQuantity + ExpiredQuantity. Expired stock stays in the balance until it is
  -- written off, but it cannot be dispensed, so it must not hide a shortage.
  COALESCE(SUM(CASE WHEN bb.QuantityOnHand > 0 AND bb.ExpirationDate > DATE(c.AsOfTimestamp)
                    THEN bb.QuantityOnHand END),0) AS UsableQuantity,
  COALESCE(SUM(CASE WHEN bb.QuantityOnHand > 0 AND bb.ExpirationDate <= DATE(c.AsOfTimestamp)
                    THEN bb.QuantityOnHand END),0) AS ExpiredQuantity
FROM PharmacyMedication pm
JOIN Medication m ON m.MedicationID = pm.MedicationID
CROSS JOIN vw_reference_clock c
LEFT JOIN vw_batch_balance bb
  ON bb.PharmacyID = pm.PharmacyID
 AND bb.MedicationID = pm.MedicationID
GROUP BY
  pm.PharmacyID,m.MedicationID,m.DisplayName,
  pm.ReorderPoint,pm.TargetDaysOnHand;

CREATE OR REPLACE VIEW vw_fefo_eligible AS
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
  AND bb.ExpirationDate > DATE(c.AsOfTimestamp);

CREATE OR REPLACE VIEW vw_fefo_queue AS
SELECT
  e.BatchID,
  e.PharmacyID,
  e.MedicationID,
  e.LotNumber,
  e.ExpirationDate,
  e.QuantityOnHand,
  -- Position in the first-expired-first-out queue of the medication at the pharmacy. Ties on the
  -- expiration date go to the lot received first, then to the lot id, so the order never varies.
  ROW_NUMBER() OVER w AS FefoRank,
  -- Units in the lots that come before this one, and including it.
  SUM(e.QuantityOnHand) OVER w - e.QuantityOnHand AS QuantityAhead,
  SUM(e.QuantityOnHand) OVER w AS CumulativeQuantity,
  DATEDIFF(e.ExpirationDate, DATE(c.AsOfTimestamp)) AS DaysToExpiry
FROM vw_fefo_eligible e
JOIN InventoryBatch b ON b.BatchID = e.BatchID
CROSS JOIN vw_reference_clock c
WINDOW w AS (
  PARTITION BY e.PharmacyID, e.MedicationID
  ORDER BY e.ExpirationDate, b.DateReceived, e.BatchID
  ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
);

CREATE OR REPLACE VIEW vw_expiring_60d AS
SELECT e.*
FROM vw_fefo_eligible e
CROSS JOIN vw_reference_clock c
WHERE e.ExpirationDate <= DATE_ADD(DATE(c.AsOfTimestamp), INTERVAL 60 DAY);

CREATE OR REPLACE VIEW vw_po_line_status AS
SELECT
  poi.POItemID,
  poi.PurchaseOrderID,
  poi.MedicationID,
  poi.PackagesOrdered,
  CAST(COALESCE(SUM(ri.PackagesReceived),0) AS SIGNED) AS PackagesReceived,
  GREATEST(CAST(poi.PackagesOrdered AS SIGNED) - CAST(COALESCE(SUM(ri.PackagesReceived),0) AS SIGNED), 0) AS PackagesOutstanding,
  CASE
    WHEN COALESCE(SUM(ri.PackagesReceived),0) = 0 THEN 'OPEN'
    WHEN COALESCE(SUM(ri.PackagesReceived),0) < poi.PackagesOrdered THEN 'PARTIAL'
    ELSE 'RECEIVED'
  END AS LineStatus
FROM PurchaseOrderItem poi
LEFT JOIN ReceiptItem ri ON ri.POItemID = poi.POItemID
GROUP BY
  poi.POItemID,poi.PurchaseOrderID,poi.MedicationID,poi.PackagesOrdered;

CREATE OR REPLACE VIEW vw_po_status AS
SELECT
  po.PurchaseOrderID,
  po.SupplierID,
  po.PharmacyID,
  po.OrderDate,
  po.ExpectedDate,
  COUNT(*) AS LineCount,
  SUM(l.PackagesOrdered) AS PackagesOrdered,
  SUM(l.PackagesReceived) AS PackagesReceived,
  SUM(l.PackagesOutstanding) AS PackagesOutstanding,
  CASE
    WHEN SUM(l.PackagesReceived) = 0 THEN 'OPEN'
    WHEN SUM(l.PackagesOutstanding) > 0 THEN 'PARTIAL'
    ELSE 'RECEIVED'
  END AS POStatus
FROM PurchaseOrder po
JOIN vw_po_line_status l ON l.PurchaseOrderID = po.PurchaseOrderID
GROUP BY
  po.PurchaseOrderID,po.SupplierID,po.PharmacyID,po.OrderDate,po.ExpectedDate;

CREATE OR REPLACE VIEW vw_units_on_order AS
SELECT
  po.PharmacyID,
  poi.MedicationID,
  SUM(l.PackagesOutstanding * poi.PackageSize) AS UnitsOnOrder,
  COUNT(*) AS LinesOnOrder,
  MIN(po.ExpectedDate) AS EarliestExpectedDate
FROM vw_po_line_status l
JOIN PurchaseOrderItem poi ON poi.POItemID = l.POItemID
JOIN PurchaseOrder po ON po.PurchaseOrderID = l.PurchaseOrderID
CROSS JOIN vw_reference_clock c
-- Valid on-order: units still outstanding on a line that is not a stale back-order, that is, whose
-- expected date is not more than 30 days before the reference time.
WHERE l.PackagesOutstanding > 0
  AND (po.ExpectedDate IS NULL
       OR po.ExpectedDate >= DATE_SUB(DATE(c.AsOfTimestamp), INTERVAL 30 DAY))
GROUP BY po.PharmacyID,poi.MedicationID;

CREATE OR REPLACE VIEW vw_low_stock AS
SELECT
  s.*,
  COALESCE(o.UnitsOnOrder,0) AS UnitsOnOrder
FROM vw_inventory_summary s
LEFT JOIN vw_units_on_order o
  ON o.PharmacyID = s.PharmacyID
 AND o.MedicationID = s.MedicationID
-- Usable stock plus valid on-order units at or below the reorder point. Expired units cannot be
-- dispensed, so they do not count.
WHERE s.UsableQuantity + COALESCE(o.UnitsOnOrder,0) <= s.ReorderPoint;

CREATE OR REPLACE VIEW vw_usage_30d AS
SELECT
  b.PharmacyID,
  b.MedicationID,
  -SUM(t.QuantityChange) AS UnitsDispensed30d,
  -SUM(t.QuantityChange * b.UnitCost) AS CostDispensed30d
FROM InventoryTransaction t
JOIN InventoryBatch b ON b.BatchID = t.BatchID
CROSS JOIN vw_reference_clock c
-- The 30 days that end at the reference time. Only dispenses count as usage.
WHERE t.TransactionType = 'DISPENSE'
  AND t.TransactionTimestamp >  DATE_SUB(c.AsOfTimestamp, INTERVAL 30 DAY)
  AND t.TransactionTimestamp <= c.AsOfTimestamp
GROUP BY b.PharmacyID,b.MedicationID;

CREATE OR REPLACE VIEW vw_reorder_suggestion AS
SELECT
  x.PharmacyID,
  x.MedicationID,
  x.DisplayName,
  x.UsableQuantity,
  x.UnitsOnOrder,
  x.ReorderPoint,
  x.TargetDaysOnHand,
  x.PackageSize,
  x.AvgDailyUsage30d,
  x.NeedsReorder,
  CASE WHEN x.NeedsReorder = 1
       THEN CEILING(GREATEST(0, x.AvgDailyUsage30d * x.TargetDaysOnHand - x.UsableQuantity - x.UnitsOnOrder) / x.PackageSize)
       ELSE 0 END AS SuggestedPackages,
  CASE WHEN x.NeedsReorder = 1
       THEN CEILING(GREATEST(0, x.AvgDailyUsage30d * x.TargetDaysOnHand - x.UsableQuantity - x.UnitsOnOrder) / x.PackageSize) * x.PackageSize
       ELSE 0 END AS SuggestedUnits,
  x.BelowReorderPoint
FROM (
  SELECT
    s.PharmacyID,
    s.MedicationID,
    s.DisplayName,
    s.UsableQuantity,
    COALESCE(o.UnitsOnOrder,0) AS UnitsOnOrder,
    s.ReorderPoint,
    s.TargetDaysOnHand,
    m.PackageSize,
    COALESCE(u.UnitsDispensed30d,0) / 30 AS AvgDailyUsage30d,
    CASE WHEN s.UsableQuantity + COALESCE(o.UnitsOnOrder,0) <= s.ReorderPoint THEN 1 ELSE 0 END AS NeedsReorder,
    -- Usable stock alone at or below the reorder point, whatever is on order. NeedsReorder also counts the
    -- units on order, so a medication can be below its reorder point and still need nothing.
    CASE WHEN s.UsableQuantity <= s.ReorderPoint THEN 1 ELSE 0 END AS BelowReorderPoint
  FROM vw_inventory_summary s
  JOIN Medication m ON m.MedicationID = s.MedicationID
  LEFT JOIN vw_units_on_order o ON o.PharmacyID = s.PharmacyID AND o.MedicationID = s.MedicationID
  LEFT JOIN vw_usage_30d u ON u.PharmacyID = s.PharmacyID AND u.MedicationID = s.MedicationID
) x;

CREATE OR REPLACE VIEW vw_inventory_turnover AS
SELECT
  s.PharmacyID,
  s.MedicationID,
  s.DisplayName,
  s.InventoryValue,
  COALESCE(u.UnitsDispensed30d,0) AS UnitsDispensed30d,
  COALESCE(u.CostDispensed30d,0) AS CostDispensed30d,
  -- Usable units divided by the average units dispensed per day; empty when nothing was dispensed.
  CASE WHEN COALESCE(u.UnitsDispensed30d,0) > 0
       THEN s.UsableQuantity / (u.UnitsDispensed30d / 30) END AS DaysOfSupply,
  -- Cost dispensed in 30 days, annualized, over the current inventory value; empty when the value is 0.
  CASE WHEN s.InventoryValue > 0
       THEN COALESCE(u.CostDispensed30d,0) * 365 / 30 / s.InventoryValue END AS AnnualizedTurnover
FROM vw_inventory_summary s
LEFT JOIN vw_usage_30d u ON u.PharmacyID = s.PharmacyID AND u.MedicationID = s.MedicationID;

CREATE OR REPLACE VIEW vw_transaction_detail AS
SELECT
  t.TransactionID,
  t.BatchID,
  b.LotNumber,
  b.MedicationID,
  b.PharmacyID,
  t.TransactionType,
  t.QuantityChange,
  t.TransactionTimestamp,
  t.RxNumber,
  t.EmployeeID,
  b.UnitCost,
  t.QuantityChange * b.UnitCost AS ValueChange
FROM InventoryTransaction t
JOIN InventoryBatch b ON b.BatchID = t.BatchID;

CREATE OR REPLACE VIEW vw_receipt_item_units AS
SELECT
  ri.ReceiptItemID,
  ri.ReceiptID,
  ri.POItemID,
  poi.MedicationID,
  ri.PackagesReceived,
  poi.PackageSize,
  ri.PackagesReceived * poi.PackageSize AS UnitsReceived
FROM ReceiptItem ri
JOIN PurchaseOrderItem poi ON poi.POItemID = ri.POItemID;

DELIMITER $$

-- Receiving rules (docs/ERD_AUDIT.md D-17, D-18, D-20). The procedures are called by the triggers
-- below, so the insert and update triggers share one definition of each rule.
CREATE PROCEDURE sp_check_receipt_line(
  IN p_receipt_item_id VARCHAR(14),
  IN p_po_item_id VARCHAR(14),
  IN p_packages INT UNSIGNED
)
BEGIN
  DECLARE v_ordered BIGINT;
  DECLARE v_received BIGINT;

  -- Lock the order line, so receipts of the same line are checked one after the other.
  SELECT PackagesOrdered
    INTO v_ordered
  FROM PurchaseOrderItem
  WHERE POItemID = p_po_item_id
  FOR UPDATE;

  -- A locking read returns the latest committed receipts.
  SELECT COALESCE(SUM(PackagesReceived),0)
    INTO v_received
  FROM ReceiptItem
  WHERE POItemID = p_po_item_id
    AND ReceiptItemID <> p_receipt_item_id
  FOR SHARE;

  IF v_received + p_packages > v_ordered THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'Received packages would exceed the packages ordered for the purchase order line';
  END IF;
END$$

CREATE PROCEDURE sp_check_batch_lineage(
  IN p_receipt_item_id VARCHAR(14),
  IN p_medication_id VARCHAR(10),
  IN p_supplier_id VARCHAR(10),
  IN p_date_received DATE,
  IN p_unit_cost DECIMAL(12,4)
)
BEGIN
  DECLARE v_medication VARCHAR(10);
  DECLARE v_supplier VARCHAR(10);
  DECLARE v_cost DECIMAL(12,4);
  DECLARE v_date DATE;

  -- Opening lots have no purchase chain, so only received lots are checked.
  IF p_receipt_item_id IS NOT NULL THEN
    SELECT poi.MedicationID, po.SupplierID, poi.UnitCost, DATE(r.ReceiptTimestamp)
      INTO v_medication, v_supplier, v_cost, v_date
    FROM ReceiptItem ri
    JOIN PurchaseOrderItem poi ON poi.POItemID = ri.POItemID
    JOIN PurchaseOrder po ON po.PurchaseOrderID = poi.PurchaseOrderID
    JOIN Receipt r ON r.ReceiptID = ri.ReceiptID
    WHERE ri.ReceiptItemID = p_receipt_item_id;

    IF p_medication_id <> v_medication THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'The lot medication must equal the medication of the purchase order line';
    END IF;
    IF p_supplier_id <> v_supplier THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'The lot supplier must equal the supplier of the purchase order';
    END IF;
    IF p_unit_cost <> v_cost THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'The lot unit cost must equal the unit cost of the purchase order line';
    END IF;
    IF p_date_received <> v_date THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'The lot received date must equal the date of the receipt';
    END IF;
  END IF;
END$$

-- Dispense by first-expired-first-out. Call it inside a transaction; it posts one DISPENSE movement
-- per lot it takes from, and refuses the whole request when the usable stock is not enough.
CREATE PROCEDURE sp_dispense_fefo(
  IN p_pharmacy_id VARCHAR(10),
  IN p_medication_id VARCHAR(10),
  IN p_quantity INT UNSIGNED,
  IN p_rx_number VARCHAR(30),
  IN p_employee_id VARCHAR(10),
  IN p_at DATETIME
)
BEGIN
  DECLARE v_at DATETIME;
  DECLARE v_done INT DEFAULT 0;
  DECLARE v_batch VARCHAR(12);
  DECLARE v_lot VARCHAR(40);
  DECLARE v_expiration DATE;
  DECLARE v_balance BIGINT;
  DECLARE v_remaining BIGINT;
  DECLARE v_available BIGINT DEFAULT 0;
  DECLARE v_take BIGINT;
  DECLARE v_rank INT DEFAULT 0;
  DECLARE v_message VARCHAR(120);

  -- Candidate lots, in FEFO order: not expired at the dispense time and already received. The
  -- locking read takes every candidate lot in that order, so two people dispensing the same
  -- medication queue up behind each other and can never deadlock.
  DECLARE lots CURSOR FOR
    SELECT BatchID, LotNumber, ExpirationDate
    FROM InventoryBatch
    WHERE PharmacyID = p_pharmacy_id
      AND MedicationID = p_medication_id
      AND ExpirationDate > DATE(v_at)
      AND DateReceived <= DATE(v_at)
    ORDER BY ExpirationDate, DateReceived, BatchID
    FOR UPDATE;
  DECLARE CONTINUE HANDLER FOR NOT FOUND SET v_done = 1;

  IF p_quantity IS NULL OR p_quantity = 0 THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'The quantity to dispense must be greater than zero';
  END IF;
  IF p_rx_number IS NULL OR TRIM(p_rx_number) = '' THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'A dispense needs an Rx number';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM Employee WHERE EmployeeID = p_employee_id) THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'The employee does not exist';
  END IF;

  -- Without a time, use the reference clock of the loaded data.
  SET v_at = COALESCE(p_at, (SELECT AsOfTimestamp FROM vw_reference_clock));
  SET v_remaining = p_quantity;

  DROP TEMPORARY TABLE IF EXISTS tmp_fefo_plan;
  CREATE TEMPORARY TABLE tmp_fefo_plan (
    FefoRank INT NOT NULL,
    BatchID VARCHAR(12) NOT NULL,
    LotNumber VARCHAR(40) NOT NULL,
    ExpirationDate DATE NOT NULL,
    QuantityTaken BIGINT NOT NULL,
    TransactionID VARCHAR(14) NULL
  );

  -- First pass: decide what to take from each lot. Nothing is written to the ledger yet.
  OPEN lots;
  scan: LOOP
    FETCH lots INTO v_batch, v_lot, v_expiration;
    IF v_done = 1 THEN
      LEAVE scan;
    END IF;

    -- A locking read returns the latest committed movements.
    SELECT COALESCE(SUM(QuantityChange),0)
      INTO v_balance
    FROM InventoryTransaction
    WHERE BatchID = v_batch
    FOR SHARE;

    IF v_balance > 0 THEN
      SET v_available = v_available + v_balance;
      IF v_remaining > 0 THEN
        SET v_take = LEAST(v_balance, v_remaining);
        SET v_rank = v_rank + 1;
        INSERT INTO tmp_fefo_plan (FefoRank, BatchID, LotNumber, ExpirationDate, QuantityTaken)
        VALUES (v_rank, v_batch, v_lot, v_expiration, v_take);
        SET v_remaining = v_remaining - v_take;
      END IF;
    END IF;
  END LOOP;
  CLOSE lots;

  -- Not enough usable stock: refuse before any movement is written.
  IF v_remaining > 0 THEN
    DROP TEMPORARY TABLE tmp_fefo_plan;
    SET v_message = CONCAT('Insufficient stock: ', p_quantity, ' requested, ', v_available, ' available');
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = v_message;
  END IF;

  -- Second pass: post the movements in one statement. The movement trigger checks each one again.
  UPDATE tmp_fefo_plan
  SET TransactionID = CONCAT('TX', HEX(RANDOM_BYTES(6)));

  INSERT INTO InventoryTransaction
    (TransactionID, BatchID, TransactionType, QuantityChange, TransactionTimestamp, RxNumber, EmployeeID)
  SELECT TransactionID, BatchID, 'DISPENSE', -QuantityTaken, v_at, p_rx_number, p_employee_id
  FROM tmp_fefo_plan
  ORDER BY FefoRank;

  SELECT FefoRank, TransactionID, BatchID, LotNumber, ExpirationDate, QuantityTaken AS QuantityDispensed
  FROM tmp_fefo_plan
  ORDER BY FefoRank;

  DROP TEMPORARY TABLE tmp_fefo_plan;
END$$

CREATE TRIGGER trg_inventory_transaction_validate
BEFORE INSERT ON InventoryTransaction
FOR EACH ROW
BEGIN
  DECLARE v_expiration DATE;
  DECLARE v_direction VARCHAR(10);
  DECLARE v_balance BIGINT;
  DECLARE v_batch VARCHAR(12);
  DECLARE v_receipt_item VARCHAR(14);
  DECLARE v_expected BIGINT;
  DECLARE v_existing BIGINT;

  -- Concurrency: lock the lot row first. Movements of one lot are then applied one at a time,
  -- so two people cannot both spend the same stock.
  SELECT BatchID, ExpirationDate, ReceiptItemID
    INTO v_batch, v_expiration, v_receipt_item
  FROM InventoryBatch
  WHERE BatchID = NEW.BatchID
  FOR UPDATE;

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

  -- Receiving rules. The lot row is already locked, so these checks cannot interleave with another
  -- movement of the same lot.
  IF v_batch IS NOT NULL AND NEW.TransactionType = 'RECEIPT' THEN
    IF v_receipt_item IS NULL THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'A RECEIPT movement needs a lot created by a receipt';
    END IF;

    SELECT ri.PackagesReceived * poi.PackageSize
      INTO v_expected
    FROM ReceiptItem ri
    JOIN PurchaseOrderItem poi ON poi.POItemID = ri.POItemID
    WHERE ri.ReceiptItemID = v_receipt_item;

    IF NEW.QuantityChange <> v_expected THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'The RECEIPT quantity must equal the packages received times the package size';
    END IF;

    SELECT COUNT(*)
      INTO v_existing
    FROM InventoryTransaction
    WHERE BatchID = NEW.BatchID AND TransactionType = 'RECEIPT'
    FOR SHARE;

    IF v_existing > 0 THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'The lot already has its RECEIPT movement';
    END IF;
  END IF;

  IF v_batch IS NOT NULL AND NEW.TransactionType = 'OPENING_BALANCE' THEN
    IF v_receipt_item IS NOT NULL THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'An OPENING_BALANCE movement applies only to opening lots';
    END IF;

    SELECT COUNT(*)
      INTO v_existing
    FROM InventoryTransaction
    WHERE BatchID = NEW.BatchID AND TransactionType = 'OPENING_BALANCE'
    FOR SHARE;

    IF v_existing > 0 THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'The lot already has its OPENING_BALANCE movement';
    END IF;
  END IF;

  -- A locking read returns the latest committed movements, not the transaction's older snapshot.
  SELECT COALESCE(SUM(QuantityChange),0)
    INTO v_balance
  FROM InventoryTransaction
  WHERE BatchID = NEW.BatchID
  FOR SHARE;

  IF v_balance + NEW.QuantityChange < 0 THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'Inventory movement would create a negative batch balance';
  END IF;
END$$

-- The ledger is append-only (audit trail, business invariant 4). A wrong movement is not edited
-- or removed: it is corrected by posting an adjustment. REPLACE and INSERT ... ON DUPLICATE KEY
-- UPDATE are covered too, because they delete or update the existing row.
CREATE TRIGGER trg_inventory_transaction_no_update
BEFORE UPDATE ON InventoryTransaction
FOR EACH ROW
SIGNAL SQLSTATE '45000'
  SET MESSAGE_TEXT = 'The ledger is append-only: a movement cannot be changed. Post a correcting adjustment instead'$$

CREATE TRIGGER trg_inventory_transaction_no_delete
BEFORE DELETE ON InventoryTransaction
FOR EACH ROW
SIGNAL SQLSTATE '45000'
  SET MESSAGE_TEXT = 'The ledger is append-only: a movement cannot be deleted. Post a correcting adjustment instead'$$

-- Receiving rules, applied when a received line or a received lot is written.
CREATE TRIGGER trg_receipt_item_check_ins
BEFORE INSERT ON ReceiptItem
FOR EACH ROW
BEGIN
  CALL sp_check_receipt_line(NEW.ReceiptItemID, NEW.POItemID, NEW.PackagesReceived);
END$$

CREATE TRIGGER trg_receipt_item_check_upd
BEFORE UPDATE ON ReceiptItem
FOR EACH ROW
BEGIN
  -- Once a received line has created its lot, the quantity and the order line are fixed: the lot
  -- and its RECEIPT movement were built from them.
  IF EXISTS (SELECT 1 FROM InventoryBatch WHERE ReceiptItemID = OLD.ReceiptItemID)
     AND (NEW.PackagesReceived <> OLD.PackagesReceived OR NEW.POItemID <> OLD.POItemID) THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'A received line that already created a lot cannot be changed';
  END IF;
  CALL sp_check_receipt_line(NEW.ReceiptItemID, NEW.POItemID, NEW.PackagesReceived);
END$$

CREATE TRIGGER trg_inventory_batch_lineage_ins
BEFORE INSERT ON InventoryBatch
FOR EACH ROW
BEGIN
  CALL sp_check_batch_lineage(NEW.ReceiptItemID, NEW.MedicationID, NEW.SupplierID, NEW.DateReceived, NEW.UnitCost);
END$$

CREATE TRIGGER trg_inventory_batch_lineage_upd
BEFORE UPDATE ON InventoryBatch
FOR EACH ROW
BEGIN
  CALL sp_check_batch_lineage(NEW.ReceiptItemID, NEW.MedicationID, NEW.SupplierID, NEW.DateReceived, NEW.UnitCost);
END$$

DELIMITER ;
