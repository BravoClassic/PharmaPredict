"""Receiving rules: what is received, how it becomes stock, and that nothing is received twice.

Rules (docs/ERD_AUDIT.md, D-17, D-18, D-20):

* A purchase order line cannot receive more packages than were ordered (checked on insert and
  update, with the order line locked so simultaneous receipts are checked one after the other).
* A lot created by a receipt must match its purchase chain: medication, supplier, unit cost and
  received date. Opening lots have no chain and are exempt.
* The RECEIPT movement of a lot must equal packages received x package size, and each lot has only
  one, so a receipt cannot be posted twice. OPENING_BALANCE is only for opening lots, one each.
* A received line that already created a lot cannot change its quantity or its order line.

Before installing anything, the migration checks that the data already in the database satisfies
the rules, and stops with an explanation if it does not.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-05
"""
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

# (what is wrong, a query that counts the rows that break the rule)
EXISTING_DATA_CHECKS = [
    ("purchase order lines received beyond the packages ordered",
     "SELECT COUNT(*) FROM (SELECT poi.POItemID FROM PurchaseOrderItem poi "
     "JOIN ReceiptItem ri ON ri.POItemID = poi.POItemID "
     "GROUP BY poi.POItemID, poi.PackagesOrdered HAVING SUM(ri.PackagesReceived) > poi.PackagesOrdered) x"),
    ("received lots that differ from their purchase chain (medication, supplier, cost or date)",
     "SELECT COUNT(*) FROM InventoryBatch b "
     "JOIN ReceiptItem ri ON ri.ReceiptItemID = b.ReceiptItemID "
     "JOIN PurchaseOrderItem poi ON poi.POItemID = ri.POItemID "
     "JOIN PurchaseOrder po ON po.PurchaseOrderID = poi.PurchaseOrderID "
     "JOIN Receipt r ON r.ReceiptID = ri.ReceiptID "
     "WHERE b.MedicationID <> poi.MedicationID OR b.SupplierID <> po.SupplierID "
     "OR b.UnitCost <> poi.UnitCost OR b.DateReceived <> DATE(r.ReceiptTimestamp)"),
    ("received lots whose RECEIPT movement is missing, repeated or has the wrong quantity",
     "SELECT COUNT(*) FROM InventoryBatch b "
     "JOIN ReceiptItem ri ON ri.ReceiptItemID = b.ReceiptItemID "
     "JOIN PurchaseOrderItem poi ON poi.POItemID = ri.POItemID "
     "LEFT JOIN (SELECT BatchID, COUNT(*) n, SUM(QuantityChange) q FROM InventoryTransaction "
     "WHERE TransactionType = 'RECEIPT' GROUP BY BatchID) t ON t.BatchID = b.BatchID "
     "WHERE COALESCE(t.n, 0) <> 1 OR t.q <> ri.PackagesReceived * poi.PackageSize"),
    ("RECEIPT movements on lots that were not created by a receipt",
     "SELECT COUNT(*) FROM InventoryTransaction t JOIN InventoryBatch b ON b.BatchID = t.BatchID "
     "WHERE t.TransactionType = 'RECEIPT' AND b.ReceiptItemID IS NULL"),
    ("OPENING_BALANCE movements on received lots, or more than one per lot",
     "SELECT (SELECT COUNT(*) FROM InventoryTransaction t JOIN InventoryBatch b ON b.BatchID = t.BatchID "
     "WHERE t.TransactionType = 'OPENING_BALANCE' AND b.ReceiptItemID IS NOT NULL) "
     "+ (SELECT COUNT(*) FROM (SELECT BatchID FROM InventoryTransaction WHERE TransactionType = 'OPENING_BALANCE' "
     "GROUP BY BatchID HAVING COUNT(*) > 1) d)"),
]

SP_CHECK_RECEIPT_LINE = r"""CREATE PROCEDURE sp_check_receipt_line(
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
END"""

SP_CHECK_BATCH_LINEAGE = r"""CREATE PROCEDURE sp_check_batch_lineage(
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
END"""

NEW_TRIGGERS = [
    r"""CREATE TRIGGER trg_receipt_item_check_ins
BEFORE INSERT ON ReceiptItem
FOR EACH ROW
BEGIN
  CALL sp_check_receipt_line(NEW.ReceiptItemID, NEW.POItemID, NEW.PackagesReceived);
END""",
    r"""CREATE TRIGGER trg_receipt_item_check_upd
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
END""",
    r"""CREATE TRIGGER trg_inventory_batch_lineage_ins
BEFORE INSERT ON InventoryBatch
FOR EACH ROW
BEGIN
  CALL sp_check_batch_lineage(NEW.ReceiptItemID, NEW.MedicationID, NEW.SupplierID, NEW.DateReceived, NEW.UnitCost);
END""",
    r"""CREATE TRIGGER trg_inventory_batch_lineage_upd
BEFORE UPDATE ON InventoryBatch
FOR EACH ROW
BEGIN
  CALL sp_check_batch_lineage(NEW.ReceiptItemID, NEW.MedicationID, NEW.SupplierID, NEW.DateReceived, NEW.UnitCost);
END""",
]

NEW_VALIDATE_TRIGGER = r"""CREATE TRIGGER trg_inventory_transaction_validate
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
END"""

OLD_VALIDATE_TRIGGER = r"""CREATE TRIGGER trg_inventory_transaction_validate
BEFORE INSERT ON InventoryTransaction
FOR EACH ROW
BEGIN
  DECLARE v_expiration DATE;
  DECLARE v_direction VARCHAR(10);
  DECLARE v_balance BIGINT;

  -- Concurrency: lock the lot row first. Movements of one lot are then applied one at a time,
  -- so two people cannot both spend the same stock.
  SELECT ExpirationDate
    INTO v_expiration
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
END"""

DROP_VALIDATE = "DROP TRIGGER IF EXISTS trg_inventory_transaction_validate"


def upgrade() -> None:
    connection = op.get_bind()
    for problem, query in EXISTING_DATA_CHECKS:
        count = connection.exec_driver_sql(query).scalar()
        if count:
            raise RuntimeError(
                f"Cannot install the receiving rules: {count} {problem} already in the database. "
                "Correct that data first (see docs/ETL_SPEC.md, rules V-32 to V-36)."
            )
    connection.exec_driver_sql(SP_CHECK_RECEIPT_LINE)
    connection.exec_driver_sql(SP_CHECK_BATCH_LINEAGE)
    for trigger in NEW_TRIGGERS:
        connection.exec_driver_sql(trigger)
    connection.exec_driver_sql(DROP_VALIDATE)
    connection.exec_driver_sql(NEW_VALIDATE_TRIGGER)


def downgrade() -> None:
    connection = op.get_bind()
    for name in ("trg_inventory_batch_lineage_upd", "trg_inventory_batch_lineage_ins",
                 "trg_receipt_item_check_upd", "trg_receipt_item_check_ins"):
        connection.exec_driver_sql(f"DROP TRIGGER IF EXISTS {name}")
    connection.exec_driver_sql("DROP PROCEDURE IF EXISTS sp_check_batch_lineage")
    connection.exec_driver_sql("DROP PROCEDURE IF EXISTS sp_check_receipt_line")
    connection.exec_driver_sql(DROP_VALIDATE)
    connection.exec_driver_sql(OLD_VALIDATE_TRIGGER)
