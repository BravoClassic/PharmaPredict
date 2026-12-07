"""Make the stock ledger append-only.

A movement that was posted cannot be changed or deleted. A mistake is corrected by posting an
adjustment (ADJUSTMENT_POS or ADJUSTMENT_NEG), so the history of what happened is never lost.

The triggers block UPDATE and DELETE for every user. They also stop REPLACE and
INSERT ... ON DUPLICATE KEY UPDATE, which delete or update the existing row. They cannot stop
TRUNCATE or DROP; in production, give the application account only SELECT and INSERT on
InventoryTransaction and keep ALTER, DROP and TRIGGER for the administrator.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

NO_UPDATE = r"""CREATE TRIGGER trg_inventory_transaction_no_update
BEFORE UPDATE ON InventoryTransaction
FOR EACH ROW
SIGNAL SQLSTATE '45000'
  SET MESSAGE_TEXT = 'The ledger is append-only: a movement cannot be changed. Post a correcting adjustment instead'"""

NO_DELETE = r"""CREATE TRIGGER trg_inventory_transaction_no_delete
BEFORE DELETE ON InventoryTransaction
FOR EACH ROW
SIGNAL SQLSTATE '45000'
  SET MESSAGE_TEXT = 'The ledger is append-only: a movement cannot be deleted. Post a correcting adjustment instead'"""


def upgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql(NO_UPDATE)
    connection.exec_driver_sql(NO_DELETE)


def downgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql("DROP TRIGGER IF EXISTS trg_inventory_transaction_no_delete")
    connection.exec_driver_sql("DROP TRIGGER IF EXISTS trg_inventory_transaction_no_update")
