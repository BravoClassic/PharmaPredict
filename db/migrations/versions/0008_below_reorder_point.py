"""vw_reorder_suggestion: add BelowReorderPoint.

vw_low_stock and NeedsReorder count the units already on order, as the source rule says. So a medication whose
usable stock is below its reorder point but whose open order covers the gap is not "low" and needs no new
order. The demo scenarios LOW_STOCK_WITH_REPLENISHMENT and HIGH_VALUE_BACKORDER_LOW_STOCK are exactly that
case. BelowReorderPoint (usable stock alone at or below the reorder point) makes them visible. The column is
added at the end; the others keep their names and positions.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-06
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

NEW_VIEW = r"""CREATE OR REPLACE VIEW vw_reorder_suggestion AS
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
) x"""

OLD_VIEW = r"""CREATE OR REPLACE VIEW vw_reorder_suggestion AS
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


def upgrade() -> None:
    op.get_bind().exec_driver_sql(NEW_VIEW)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(OLD_VIEW)
