"""Usable stock in the inventory summary, and in the low-stock list.

Expired stock stays in a lot's balance until it is written off (an EXPIRATION movement), but it
cannot be dispensed. vw_inventory_summary now splits the balance of each medication into
UsableQuantity (lots not expired at the reference time) and ExpiredQuantity, and its
EarliestActiveExpiration only looks at usable lots. vw_low_stock compares the usable stock with the
reorder point, so expired units cannot hide a shortage.

(docs/ERD_AUDIT.md, D-21. The units already on order are not part of the comparison yet: that is
decided with the reorder reports in DB-07.)

The old columns keep their names and positions; the two new ones are added at the end.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-05
"""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

NEW_SUMMARY = r"""CREATE OR REPLACE VIEW vw_inventory_summary AS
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
  pm.ReorderPoint,pm.TargetDaysOnHand"""

NEW_LOW_STOCK = r"""CREATE OR REPLACE VIEW vw_low_stock AS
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

OLD_SUMMARY = r"""CREATE OR REPLACE VIEW vw_inventory_summary AS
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
  pm.ReorderPoint,pm.TargetDaysOnHand"""

OLD_LOW_STOCK = r"""CREATE OR REPLACE VIEW vw_low_stock AS
SELECT
  s.*,
  COALESCE(o.UnitsOnOrder,0) AS UnitsOnOrder
FROM vw_inventory_summary s
LEFT JOIN vw_units_on_order o
  ON o.PharmacyID = s.PharmacyID
 AND o.MedicationID = s.MedicationID
WHERE s.QuantityOnHand <= s.ReorderPoint"""


def upgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql(NEW_SUMMARY)
    connection.exec_driver_sql(NEW_LOW_STOCK)  # recreated because "s.*" is expanded when the view is created


def downgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql(OLD_SUMMARY)
    connection.exec_driver_sql(OLD_LOW_STOCK)
