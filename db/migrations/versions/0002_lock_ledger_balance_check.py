"""Make the stock-movement trigger safe when several people post at the same time.

Before, the trigger added up the balance of a lot with an ordinary read. Two movements posted
at the same moment could both see the old balance and both be accepted, leaving the lot negative.
Now the trigger locks the lot row first and reads the ledger with a locking read, so movements of
one lot are checked one after the other against the latest committed balance.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

DROP_TRIGGER = "DROP TRIGGER IF EXISTS trg_inventory_transaction_validate"

NEW_TRIGGER = r"""CREATE TRIGGER trg_inventory_transaction_validate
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

OLD_TRIGGER = r"""CREATE TRIGGER trg_inventory_transaction_validate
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
END"""


def upgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql(DROP_TRIGGER)
    connection.exec_driver_sql(NEW_TRIGGER)


def downgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql(DROP_TRIGGER)
    connection.exec_driver_sql(OLD_TRIGGER)
