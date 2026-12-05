"""The ledger is append-only: a posted movement cannot be changed or deleted.

A mistake is corrected by posting an adjustment. Each test runs in a transaction that is rolled
back, against the seed data of conftest (the ledger holds one movement, ZTS, of +100 units).
"""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from db_support import TRIGGER_SIGNAL, build, error_code, error_message, insert

SEED_ID = "ZTS"


def rejected(conn, sql, **params):
    with pytest.raises(DBAPIError) as info:
        conn.execute(text(sql), params)
    assert error_code(info.value) == TRIGGER_SIGNAL
    assert "append-only" in error_message(info.value)
    return info.value


def quantity(conn, tx_id=SEED_ID):
    return conn.scalar(text("SELECT QuantityChange FROM InventoryTransaction WHERE TransactionID = :i"), {"i": tx_id})


@pytest.mark.parametrize("column,value", [
    ("TransactionID", "ZCHANGED"),
    ("BatchID", "ZBS"),
    ("TransactionType", "ADJUSTMENT_POS"),
    ("QuantityChange", 5),
    ("TransactionTimestamp", "2015-11-01 09:00:00"),
    ("RxNumber", "RX-NEW"),
    ("EmployeeID", "ZES"),
])
def test_no_column_of_a_movement_can_be_changed(conn, refs, column, value):
    rejected(conn, f"UPDATE InventoryTransaction SET {column} = :v WHERE TransactionID = :i", v=value, i=SEED_ID)
    assert quantity(conn) == 100


def test_an_update_that_changes_nothing_is_still_refused(conn, refs):
    rejected(conn, "UPDATE InventoryTransaction SET QuantityChange = QuantityChange WHERE TransactionID = :i", i=SEED_ID)


def test_an_update_of_many_movements_is_refused(conn, refs):
    insert(conn, "InventoryTransaction", build("InventoryTransaction", "I1", refs))
    rejected(conn, "UPDATE InventoryTransaction SET RxNumber = RxNumber WHERE BatchID = :b", b=refs["bat"])


def test_a_movement_cannot_be_deleted(conn, refs):
    rejected(conn, "DELETE FROM InventoryTransaction WHERE TransactionID = :i", i=SEED_ID)
    assert quantity(conn) == 100


def test_the_whole_ledger_cannot_be_deleted(conn, refs):
    rejected(conn, "DELETE FROM InventoryTransaction")
    assert conn.scalar(text("SELECT COUNT(*) FROM InventoryTransaction WHERE TransactionID = :i"), {"i": SEED_ID}) == 1


def an_adjustment(conn, refs):
    """A movement the insert rules accept, so that the delete or update rule is the one that decides."""
    row = {**build("InventoryTransaction", "ADJ", refs), "TransactionType": "ADJUSTMENT_POS", "QuantityChange": 5}
    insert(conn, "InventoryTransaction", row)
    return row["TransactionID"]


def test_replace_cannot_be_used_to_overwrite_a_movement(conn, refs):
    tx = an_adjustment(conn, refs)
    err = rejected(conn, "REPLACE INTO InventoryTransaction (TransactionID, BatchID, TransactionType, QuantityChange, "
                         "TransactionTimestamp, EmployeeID) VALUES (:i, :b, 'ADJUSTMENT_POS', 1, '2015-11-01 09:00:00', :e)",
                   i=tx, b=refs["bat"], e=refs["emp"])
    assert "cannot be deleted" in str(err)  # REPLACE deletes the old row first
    assert quantity(conn, tx) == 5


def test_insert_on_duplicate_key_update_cannot_overwrite_a_movement(conn, refs):
    tx = an_adjustment(conn, refs)
    err = rejected(conn, "INSERT INTO InventoryTransaction (TransactionID, BatchID, TransactionType, QuantityChange, "
                         "TransactionTimestamp, EmployeeID) VALUES (:i, :b, 'ADJUSTMENT_POS', 1, '2015-11-01 09:00:00', :e) "
                         "ON DUPLICATE KEY UPDATE QuantityChange = 1",
                   i=tx, b=refs["bat"], e=refs["emp"])
    assert "cannot be changed" in str(err)
    assert quantity(conn, tx) == 5


def test_a_statement_that_matches_no_movement_does_nothing(conn, refs):
    conn.execute(text("UPDATE InventoryTransaction SET QuantityChange = 1 WHERE TransactionID = 'NO_SUCH_MOVEMENT'"))
    conn.execute(text("DELETE FROM InventoryTransaction WHERE TransactionID = 'NO_SUCH_MOVEMENT'"))


def test_a_mistake_is_corrected_by_posting_an_adjustment(conn, refs):
    """The way to fix a wrong +100 is a -10 adjustment. The history keeps both movements."""
    insert(conn, "InventoryTransaction", {
        **build("InventoryTransaction", "ADJ", refs), "TransactionType": "ADJUSTMENT_NEG", "QuantityChange": -10,
    })
    assert conn.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = :b"), {"b": refs["bat"]}) == 90
    assert conn.scalar(text("SELECT COUNT(*) FROM InventoryTransaction WHERE BatchID = :b"), {"b": refs["bat"]}) == 2
