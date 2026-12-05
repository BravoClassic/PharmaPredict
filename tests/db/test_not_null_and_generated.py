"""Mandatory columns and generated columns."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from db_support import (
    GENERATED_NOT_WRITABLE, NULL_NOT_ALLOWED, OPTIONAL_COLUMNS, TABLES, build, error_code,
    insert, received_lot_values,
)


def mandatory_columns(conn):
    """Columns declared NOT NULL that the database does not fill in by itself."""
    return conn.execute(text(
        "SELECT c.table_name, c.column_name FROM information_schema.columns c "
        "JOIN information_schema.tables t "
        "  ON t.table_schema = c.table_schema AND t.table_name = c.table_name "
        "WHERE c.table_schema = DATABASE() AND t.table_type = 'BASE TABLE' "
        "  AND c.is_nullable = 'NO' AND c.table_name NOT IN ('alembic_version') "
        "  AND c.extra NOT LIKE '%auto_increment%' AND c.extra NOT LIKE '%GENERATED%' "
        "ORDER BY c.table_name, c.ordinal_position"
    )).all()


def test_only_the_expected_columns_are_optional(conn):
    """Fixes the list of optional columns, so making one mandatory or optional is noticed."""
    found = {tuple(row) for row in conn.execute(text(
        "SELECT c.table_name, c.column_name FROM information_schema.columns c "
        "JOIN information_schema.tables t "
        "  ON t.table_schema = c.table_schema AND t.table_name = c.table_name "
        "WHERE c.table_schema = DATABASE() AND t.table_type = 'BASE TABLE' "
        "  AND c.is_nullable = 'YES' AND c.table_name NOT IN ('alembic_version')"
    )).all()}
    assert found == OPTIONAL_COLUMNS


def test_a_null_in_a_mandatory_column_is_rejected(conn, refs):
    failures = []
    checked = 0
    for table, column in mandatory_columns(conn):
        row = build(table, "N1", refs)
        row[column] = None
        checked += 1
        try:
            insert(conn, table, row)
        except DBAPIError as exc:
            if error_code(exc) != NULL_NOT_ALLOWED:
                failures.append(f"{table}.{column}: error {error_code(exc)} instead of {NULL_NOT_ALLOWED}")
        else:
            failures.append(f"{table}.{column}: a NULL was accepted")
    assert checked > 50  # guards against an empty query
    assert not failures, "\n".join(failures)


def test_a_complete_row_is_accepted_in_every_table(conn, refs):
    for table in TABLES:
        insert(conn, table, build(table, "N2", refs))  # must not raise


def test_display_name_is_generated_from_name_and_strength(conn, refs):
    row = insert(conn, "Medication", build("Medication", "G1", refs))
    value = conn.scalar(
        text("SELECT DisplayName FROM Medication WHERE MedicationID = :id"),
        {"id": row["MedicationID"]},
    )
    assert value == f"{row['GenericName']} {row['Strength']}"


def test_display_name_cannot_be_written(conn, refs):
    row = {**build("Medication", "G2", refs), "DisplayName": "Hand written"}
    with pytest.raises(DBAPIError) as info:
        insert(conn, "Medication", row)
    assert error_code(info.value) == GENERATED_NOT_WRITABLE


def test_source_type_is_opening_without_receipt_item(conn, refs):
    row = insert(conn, "InventoryBatch", build("InventoryBatch", "G3", refs))
    value = conn.scalar(
        text("SELECT SourceType FROM InventoryBatch WHERE BatchID = :id"), {"id": row["BatchID"]}
    )
    assert value == "OPENING"


def test_source_type_is_receipt_with_receipt_item(conn, refs):
    row = insert(conn, "InventoryBatch", {**build("InventoryBatch", "G4", refs), **received_lot_values(refs)})
    value = conn.scalar(
        text("SELECT SourceType FROM InventoryBatch WHERE BatchID = :id"), {"id": row["BatchID"]}
    )
    assert value == "RECEIPT"


def test_source_type_cannot_be_written(conn, refs):
    row = {**build("InventoryBatch", "G5", refs), "SourceType": "RECEIPT"}
    with pytest.raises(DBAPIError) as info:
        insert(conn, "InventoryBatch", row)
    assert error_code(info.value) == GENERATED_NOT_WRITABLE
