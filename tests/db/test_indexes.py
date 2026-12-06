"""Ledger indexes of migration 0009 and the plans that rely on them (DB-08)."""
import pytest
from sqlalchemy import text


def index_columns(conn, name):
    return conn.execute(text(
        "SELECT column_name FROM information_schema.statistics WHERE table_schema = DATABASE() "
        "AND table_name = 'InventoryTransaction' AND index_name = :n ORDER BY seq_in_index"), {"n": name}).scalars().all()


def test_the_ledger_has_the_indexes_the_queries_need(conn):
    assert index_columns(conn, "ix_txn_batch_time_qty") == ["BatchID", "TransactionTimestamp", "QuantityChange"]
    assert index_columns(conn, "ix_txn_time") == ["TransactionTimestamp"]
    assert index_columns(conn, "ix_txn_batch_time") == []  # replaced: the new index starts with the same two columns


def test_the_foreign_key_on_the_lot_still_has_an_index_to_use(conn):
    first = conn.execute(text(
        "SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema = DATABASE() "
        "AND table_name = 'InventoryTransaction' AND seq_in_index = 1 AND column_name = 'BatchID'")).scalar()
    assert first >= 1


@pytest.fixture
def real(conn):
    if conn.scalar(text("SELECT COUNT(*) FROM InventoryTransaction")) < 50_000:
        pytest.skip("the full ledger is not loaded: plans on a small table do not show the indexes")
    return conn


def plan(conn, sql):
    return "\n".join(r[0] for r in conn.execute(text("EXPLAIN FORMAT=TREE " + sql)))


def test_the_balance_of_all_lots_is_read_from_the_index_alone(real):
    assert "Covering index lookup on t using ix_txn_batch_time_qty" in plan(real, "SELECT * FROM vw_batch_balance")


def test_the_reference_clock_is_a_single_index_read(real):
    assert "Rows fetched before execution" in plan(real, "SELECT * FROM vw_reference_clock")


def test_usage_of_the_last_30_days_is_a_range_scan_on_the_time_index(real):
    assert "Index range scan on t using ix_txn_time" in plan(real, "SELECT * FROM vw_usage_30d")


def test_the_history_of_one_lot_uses_the_lot_and_time_index(real):
    text_plan = plan(real, "SELECT * FROM InventoryTransaction WHERE BatchID = 'BAT00007' ORDER BY TransactionTimestamp")
    assert "ix_txn_batch_time_qty" in text_plan and "Sort" not in text_plan  # already in time order, no sort step
