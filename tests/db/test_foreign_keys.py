"""Foreign keys: a row that points at a missing parent is rejected."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from db_support import (
    FOREIGN_KEY_FAILS, FOREIGN_KEYS, MISSING_INT, MISSING_TEXT, build, error_code,
    error_message, insert,
)


def test_the_database_has_exactly_the_expected_foreign_keys(conn):
    found = conn.execute(text(
        "SELECT constraint_name FROM information_schema.referential_constraints "
        "WHERE constraint_schema = DATABASE()"
    )).scalars().all()
    assert sorted(found) == sorted(name for name, _, _ in FOREIGN_KEYS)


@pytest.mark.parametrize(
    "constraint,table,column", FOREIGN_KEYS, ids=[name for name, _, _ in FOREIGN_KEYS]
)
def test_missing_parent_is_rejected(conn, refs, constraint, table, column):
    row = build(table, "F1", refs)
    row[column] = MISSING_INT if column == "ManufacturerID" else MISSING_TEXT

    with pytest.raises(DBAPIError) as info:
        insert(conn, table, row)

    assert error_code(info.value) == FOREIGN_KEY_FAILS
    assert constraint in error_message(info.value)


def test_optional_foreign_key_accepts_null(conn, refs):
    """Opening lots have no receipt item: that link is the only optional one."""
    row = build("InventoryBatch", "F2", refs)
    assert row["ReceiptItemID"] is None
    insert(conn, "InventoryBatch", row)  # must not raise
