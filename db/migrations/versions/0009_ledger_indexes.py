"""Ledger indexes found with EXPLAIN ANALYZE on the full ledger (DB-08).

Measured on 93,197 movements (docs/PERFORMANCE.md):
  * ix_txn_batch_time (BatchID, TransactionTimestamp) becomes ix_txn_batch_time_qty
    (BatchID, TransactionTimestamp, QuantityChange). The balance of a lot is a sum of QuantityChange, so with
    the quantity in the index the sum is answered from the index alone. Every view built on vw_batch_balance
    went from about 145 ms to about 55 ms. The new index starts with the same two columns, so every lookup the
    old one served still works, and it still serves the foreign key on BatchID.
  * ix_txn_time (TransactionTimestamp) is new. vw_reference_clock is the latest movement time, read by most
    views and by the FEFO procedure; with the index it is a single index read (6 ms to 0.2 ms), and the
    dispense procedure went from about 18 ms to about 1.5 ms.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-06
"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    # The new index is created first: the foreign key on BatchID always needs one.
    connection.exec_driver_sql(
        "CREATE INDEX ix_txn_batch_time_qty ON InventoryTransaction (BatchID, TransactionTimestamp, QuantityChange)")
    connection.exec_driver_sql("DROP INDEX ix_txn_batch_time ON InventoryTransaction")
    connection.exec_driver_sql("CREATE INDEX ix_txn_time ON InventoryTransaction (TransactionTimestamp)")


def downgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql("CREATE INDEX ix_txn_batch_time ON InventoryTransaction (BatchID, TransactionTimestamp)")
    connection.exec_driver_sql("DROP INDEX ix_txn_batch_time_qty ON InventoryTransaction")
    connection.exec_driver_sql("DROP INDEX ix_txn_time ON InventoryTransaction")
