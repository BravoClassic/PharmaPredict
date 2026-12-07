"""Primary keys: every table has one, and a duplicate key is rejected."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from db_support import (
    DUPLICATE_KEY, PRIMARY_KEYS, TABLES, build, error_code, error_message, insert,
)


def test_every_table_has_the_expected_primary_key(conn):
    rows = conn.execute(text(
        "SELECT table_name, column_name FROM information_schema.key_column_usage "
        "WHERE table_schema = DATABASE() AND constraint_name = 'PRIMARY' "
        "AND table_name NOT IN ('alembic_version') "
        "ORDER BY table_name, ordinal_position"
    )).all()
    found = {}
    for table, column in rows:
        found.setdefault(table, []).append(column)
    assert found == PRIMARY_KEYS


@pytest.mark.parametrize("table", TABLES)
def test_duplicate_primary_key_is_rejected(conn, refs, table):
    first = insert(conn, table, build(table, "P1", refs))
    second = build(table, "P2", refs)  # differs everywhere except the key we copy
    for column in PRIMARY_KEYS[table]:
        second[column] = first[column]

    with pytest.raises(DBAPIError) as info:
        insert(conn, table, second)

    assert error_code(info.value) == DUPLICATE_KEY
    assert "PRIMARY" in error_message(info.value)
