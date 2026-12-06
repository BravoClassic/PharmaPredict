"""Reporting views: PO status per line and per order, valid on-order units, reorder suggestions, turnover.

What changes (docs/ERD_AUDIT.md, D-21, D-22, D-23):
  * vw_po_status was per order line. It is renamed vw_po_line_status (new column PackagesOutstanding)
    and vw_po_status is now one row per purchase order, as the data dictionary defines it.
  * vw_units_on_order defines what a "valid" on-order line is: units still outstanding on a line whose
    expected date is not more than 30 days before the reference time (older lines are treated as stale
    back-orders and ignored). Old columns keep their names and positions; two are added at the end.
  * vw_low_stock now follows the source rule: usable stock PLUS valid on-order units at or below the
    reorder point.
  * New: vw_transaction_detail, vw_receipt_item_units, vw_usage_30d, vw_reorder_suggestion and
    vw_inventory_turnover.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-06
"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

# Lines whose expected date is older than this many days before the reference time no longer count as
# "on order". Change it here and in db/schema.sql together (the migration test compares both).
ON_ORDER_GRACE_DAYS = 30

PO_LINE_STATUS = r"""CREATE OR REPLACE VIEW vw_po_line_status AS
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
  poi.POItemID,poi.PurchaseOrderID,poi.MedicationID,poi.PackagesOrdered"""

PO_STATUS = r"""CREATE OR REPLACE VIEW vw_po_status AS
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
  po.PurchaseOrderID,po.SupplierID,po.PharmacyID,po.OrderDate,po.ExpectedDate"""

UNITS_ON_ORDER = rf"""CREATE OR REPLACE VIEW vw_units_on_order AS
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
-- expected date is not more than {ON_ORDER_GRACE_DAYS} days before the reference time.
WHERE l.PackagesOutstanding > 0
  AND (po.ExpectedDate IS NULL
       OR po.ExpectedDate >= DATE_SUB(DATE(c.AsOfTimestamp), INTERVAL {ON_ORDER_GRACE_DAYS} DAY))
GROUP BY po.PharmacyID,poi.MedicationID"""

LOW_STOCK = r"""CREATE OR REPLACE VIEW vw_low_stock AS
SELECT
  s.*,
  COALESCE(o.UnitsOnOrder,0) AS UnitsOnOrder
FROM vw_inventory_summary s
LEFT JOIN vw_units_on_order o
  ON o.PharmacyID = s.PharmacyID
 AND o.MedicationID = s.MedicationID
-- Usable stock plus valid on-order units at or below the reorder point. Expired units cannot be
-- dispensed, so they do not count.
WHERE s.UsableQuantity + COALESCE(o.UnitsOnOrder,0) <= s.ReorderPoint"""

TRANSACTION_DETAIL = r"""CREATE OR REPLACE VIEW vw_transaction_detail AS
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
JOIN InventoryBatch b ON b.BatchID = t.BatchID"""

RECEIPT_ITEM_UNITS = r"""CREATE OR REPLACE VIEW vw_receipt_item_units AS
SELECT
  ri.ReceiptItemID,
  ri.ReceiptID,
  ri.POItemID,
  poi.MedicationID,
  ri.PackagesReceived,
  poi.PackageSize,
  ri.PackagesReceived * poi.PackageSize AS UnitsReceived
FROM ReceiptItem ri
JOIN PurchaseOrderItem poi ON poi.POItemID = ri.POItemID"""

USAGE_30D = r"""CREATE OR REPLACE VIEW vw_usage_30d AS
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
GROUP BY b.PharmacyID,b.MedicationID"""

REORDER_SUGGESTION = r"""CREATE OR REPLACE VIEW vw_reorder_suggestion AS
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
       ELSE 0 END AS SuggestedUnits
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
    CASE WHEN s.UsableQuantity + COALESCE(o.UnitsOnOrder,0) <= s.ReorderPoint THEN 1 ELSE 0 END AS NeedsReorder
  FROM vw_inventory_summary s
  JOIN Medication m ON m.MedicationID = s.MedicationID
  LEFT JOIN vw_units_on_order o ON o.PharmacyID = s.PharmacyID AND o.MedicationID = s.MedicationID
  LEFT JOIN vw_usage_30d u ON u.PharmacyID = s.PharmacyID AND u.MedicationID = s.MedicationID
) x"""

INVENTORY_TURNOVER = r"""CREATE OR REPLACE VIEW vw_inventory_turnover AS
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
LEFT JOIN vw_usage_30d u ON u.PharmacyID = s.PharmacyID AND u.MedicationID = s.MedicationID"""

OLD_PO_STATUS = r"""CREATE OR REPLACE VIEW vw_po_status AS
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
  po.PurchaseOrderID,poi.POItemID,poi.MedicationID,poi.PackagesOrdered"""

OLD_UNITS_ON_ORDER = r"""CREATE OR REPLACE VIEW vw_units_on_order AS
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
GROUP BY po.PharmacyID,poi.MedicationID"""

OLD_LOW_STOCK = r"""CREATE OR REPLACE VIEW vw_low_stock AS
SELECT
  s.*,
  COALESCE(o.UnitsOnOrder,0) AS UnitsOnOrder
FROM vw_inventory_summary s
LEFT JOIN vw_units_on_order o
  ON o.PharmacyID = s.PharmacyID
 AND o.MedicationID = s.MedicationID
-- Only usable stock counts: expired units cannot be dispensed. Units already on order are shown but
-- not yet part of the comparison.
WHERE s.UsableQuantity <= s.ReorderPoint"""

# In dependency order (a view comes after the views it reads).
NEW_VIEWS = [PO_LINE_STATUS, PO_STATUS, UNITS_ON_ORDER, LOW_STOCK, USAGE_30D, REORDER_SUGGESTION,
             INVENTORY_TURNOVER, TRANSACTION_DETAIL, RECEIPT_ITEM_UNITS]
NEW_VIEW_NAMES = ["vw_po_line_status", "vw_po_status", "vw_units_on_order", "vw_low_stock", "vw_usage_30d",
                  "vw_reorder_suggestion", "vw_inventory_turnover", "vw_transaction_detail",
                  "vw_receipt_item_units"]
ADDED_ONLY = ["vw_inventory_turnover", "vw_reorder_suggestion", "vw_usage_30d", "vw_transaction_detail",
              "vw_receipt_item_units", "vw_po_line_status"]


def upgrade() -> None:
    connection = op.get_bind()
    for statement in NEW_VIEWS:
        connection.exec_driver_sql(statement)


def downgrade() -> None:
    connection = op.get_bind()
    for name in ADDED_ONLY:
        connection.exec_driver_sql(f"DROP VIEW IF EXISTS {name}")
    connection.exec_driver_sql(OLD_PO_STATUS)
    connection.exec_driver_sql(OLD_UNITS_ON_ORDER)
    connection.exec_driver_sql(OLD_LOW_STOCK)
