"""First-expired-first-out: the queue view and an atomic dispense procedure.

* vw_fefo_queue lists the lots that can be dispensed, in FEFO order, with their position, the units
  ahead of them and the running total. Expired and empty lots are not in it.
* sp_dispense_fefo(pharmacy, medication, quantity, rx, employee, at) takes the quantity from the
  lots in that order and posts one DISPENSE movement per lot. It locks the candidate lots in FEFO
  order (so simultaneous dispenses queue up and cannot deadlock) and refuses the whole request, before
  writing anything, when the usable stock is not enough. It must be called inside a transaction: it
  does not start one, because that would commit the caller's work.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-05
"""
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

FEFO_QUEUE_VIEW = r"""CREATE OR REPLACE VIEW vw_fefo_queue AS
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
)"""

DISPENSE_PROCEDURE = r"""CREATE PROCEDURE sp_dispense_fefo(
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
END"""


def upgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql(FEFO_QUEUE_VIEW)
    connection.exec_driver_sql(DISPENSE_PROCEDURE)


def downgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql("DROP PROCEDURE IF EXISTS sp_dispense_fefo")
    connection.exec_driver_sql("DROP VIEW IF EXISTS vw_fefo_queue")
