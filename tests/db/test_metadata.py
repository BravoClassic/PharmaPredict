"""Table metadata: every table and every column is documented in the database."""
from sqlalchemy import text

from db_support import PRIMARY_KEYS


def test_every_table_has_a_comment(conn):
    missing = conn.execute(text(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE' "
        "  AND table_name NOT IN ('alembic_version') "
        "  AND (table_comment IS NULL OR table_comment = '')"
    )).scalars().all()
    assert not missing, f"tables without a comment: {missing}"


def test_every_column_has_a_comment(conn):
    missing = conn.execute(text(
        "SELECT CONCAT(c.table_name, '.', c.column_name) FROM information_schema.columns c "
        "JOIN information_schema.tables t "
        "  ON t.table_schema = c.table_schema AND t.table_name = c.table_name "
        "WHERE c.table_schema = DATABASE() AND t.table_type = 'BASE TABLE' "
        "  AND c.table_name NOT IN ('alembic_version') "
        "  AND (c.column_comment IS NULL OR c.column_comment = '')"
    )).scalars().all()
    assert not missing, f"columns without a comment: {missing}"


def test_the_schema_has_the_expected_tables(conn):
    found = conn.execute(text(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE' "
        "  AND table_name NOT IN ('alembic_version')"
    )).scalars().all()
    assert set(found) == set(PRIMARY_KEYS)
