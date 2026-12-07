"""Alembic migrations: the baseline equals db/schema.sql and can be undone and redone.

The tests build throw-away databases named pharmapredict_mig_*, so they never touch the
working database. They need permission to create such databases (see docs/LOCAL_SETUP.md)
and are skipped without it.
"""
import sys
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "etl"))
from etl_support import to_frames, valid_rows  # noqa: E402
from db_support import alembic_config, split_sql_script  # noqa: E402
from workbook_etl.load import build_rows, load  # noqa: E402
from workbook_etl.validate import validate_and_convert  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
CHARSET = "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
FROM_SQL, FROM_ALEMBIC = "pharmapredict_mig_sql", "pharmapredict_mig_alembic"


@pytest.fixture(scope="module")
def scratch(engine):
    """Create two empty scratch databases; drop them when the tests are done."""
    def reset():
        with engine.begin() as conn:
            for name in (FROM_SQL, FROM_ALEMBIC):
                conn.execute(text(f"DROP DATABASE IF EXISTS {name}"))
                conn.execute(text(f"CREATE DATABASE {name} {CHARSET}"))
    try:
        reset()
    except DBAPIError:
        pytest.skip("the database user cannot create pharmapredict_* databases")
    yield {name: engine.url.set(database=name) for name in (FROM_SQL, FROM_ALEMBIC)}
    with engine.begin() as conn:
        for name in (FROM_SQL, FROM_ALEMBIC):
            conn.execute(text(f"DROP DATABASE IF EXISTS {name}"))


def load_schema_sql(url) -> None:
    """Run db/schema.sql in the scratch database (without its CREATE DATABASE and USE)."""
    engine = create_engine(url)
    with engine.begin() as conn:
        for statement in split_sql_script((ROOT / "db" / "schema.sql").read_text()):
            head = "\n".join(l for l in statement.split("\n") if not l.strip().startswith("--")).strip().upper()
            if head.startswith(("CREATE DATABASE", "USE ")):
                continue
            conn.exec_driver_sql(statement)
    engine.dispose()


def snapshot(url, name: str) -> dict:
    """Everything that defines the schema, with the database name masked."""
    engine = create_engine(url)
    p = {"db": name}
    skip = "table_name <> 'alembic_version'"
    queries = {
        "tables": f"SELECT table_name, table_type, table_collation, table_comment, engine FROM information_schema.tables WHERE table_schema = :db AND {skip} ORDER BY table_name",
        "columns": f"SELECT table_name, ordinal_position, column_name, column_type, is_nullable, column_default, extra, generation_expression, column_comment, collation_name FROM information_schema.columns WHERE table_schema = :db AND {skip} ORDER BY table_name, ordinal_position",
        "constraints": f"SELECT table_name, constraint_name, constraint_type FROM information_schema.table_constraints WHERE table_schema = :db AND {skip} ORDER BY table_name, constraint_name",
        "keys": f"SELECT table_name, constraint_name, ordinal_position, column_name, referenced_table_name, referenced_column_name FROM information_schema.key_column_usage WHERE table_schema = :db AND {skip} ORDER BY table_name, constraint_name, ordinal_position",
        "foreign_key_rules": "SELECT constraint_name, update_rule, delete_rule, referenced_table_name FROM information_schema.referential_constraints WHERE constraint_schema = :db AND table_name <> 'alembic_version' ORDER BY constraint_name",
        "checks": "SELECT cc.constraint_name, cc.check_clause FROM information_schema.check_constraints cc WHERE cc.constraint_schema = :db ORDER BY cc.constraint_name",
        "indexes": f"SELECT table_name, index_name, non_unique, seq_in_index, column_name, index_type FROM information_schema.statistics WHERE table_schema = :db AND {skip} ORDER BY table_name, index_name, seq_in_index",
        "views": "SELECT table_name, view_definition FROM information_schema.views WHERE table_schema = :db ORDER BY table_name",
        "routines": "SELECT routine_name, routine_type, routine_definition, security_type FROM information_schema.routines WHERE routine_schema = :db ORDER BY routine_name",
        "parameters": "SELECT specific_name, ordinal_position, parameter_mode, parameter_name, dtd_identifier FROM information_schema.parameters WHERE specific_schema = :db ORDER BY specific_name, ordinal_position",
        "triggers": "SELECT trigger_name, event_manipulation, event_object_table, action_timing, action_statement FROM information_schema.triggers WHERE trigger_schema = :db ORDER BY trigger_name",
    }
    with engine.connect() as conn:
        result = {key: [tuple(r) for r in conn.execute(text(sql), p).all()] for key, sql in queries.items()}
        result["transaction_types"] = [tuple(r) for r in conn.execute(text("SELECT * FROM TransactionType ORDER BY 1")).all()]
    engine.dispose()
    masked = {}
    for key, rows in result.items():
        masked[key] = [tuple(v.replace(name, "<DB>") if isinstance(v, str) else v for v in row) for row in rows]
    return masked


def objects_left(url, name: str) -> list:
    engine = create_engine(url)
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = :db "
            "AND table_name <> 'alembic_version'"), {"db": name}).scalars().all()
        rows += conn.execute(text(
            "SELECT trigger_name FROM information_schema.triggers WHERE trigger_schema = :db"), {"db": name}).scalars().all()
        rows += conn.execute(text(
            "SELECT routine_name FROM information_schema.routines WHERE routine_schema = :db"), {"db": name}).scalars().all()
    engine.dispose()
    return rows


def test_baseline_migration_equals_schema_sql(scratch):
    load_schema_sql(scratch[FROM_SQL])
    command.upgrade(alembic_config(scratch[FROM_ALEMBIC]), "head")

    expected = snapshot(scratch[FROM_SQL], FROM_SQL)
    actual = snapshot(scratch[FROM_ALEMBIC], FROM_ALEMBIC)
    assert len(expected["tables"]) == 29  # 14 tables and 15 views: guards against an empty comparison
    for part in expected:
        assert actual[part] == expected[part], f"the migration differs from schema.sql in: {part}"


def test_downgrade_removes_everything_and_upgrade_restores_it(scratch):
    url = scratch[FROM_ALEMBIC]
    config = alembic_config(url)
    command.upgrade(config, "head")
    before = snapshot(url, FROM_ALEMBIC)

    command.downgrade(config, "base")
    assert objects_left(url, FROM_ALEMBIC) == []

    command.upgrade(config, "head")
    assert snapshot(url, FROM_ALEMBIC) == before


def schema_objects(url, name):
    """(trigger names, routine names, text of the movement trigger)"""
    engine = create_engine(url)
    with engine.connect() as conn:
        triggers = conn.execute(text("SELECT trigger_name FROM information_schema.triggers "
                                     "WHERE trigger_schema = :db ORDER BY trigger_name"), {"db": name}).scalars().all()
        routines = conn.execute(text("SELECT routine_name FROM information_schema.routines "
                                     "WHERE routine_schema = :db ORDER BY routine_name"), {"db": name}).scalars().all()
        body = conn.scalar(text("SELECT action_statement FROM information_schema.triggers WHERE trigger_schema = :db "
                                "AND trigger_name = 'trg_inventory_transaction_validate'"), {"db": name})
    engine.dispose()
    return triggers, routines, body


def views_of(url, name):
    engine = create_engine(url)
    with engine.connect() as conn:
        views = conn.execute(text("SELECT table_name FROM information_schema.views WHERE table_schema = :db"), {"db": name}).scalars().all()
    engine.dispose()
    return views


def view_columns(url, name, view):
    engine = create_engine(url)
    with engine.connect() as conn:
        cols = conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_schema = :db "
                                 "AND table_name = :v"), {"db": name, "v": view}).scalars().all()
    engine.dispose()
    return cols


def transaction_indexes(url, name):
    engine = create_engine(url)
    with engine.connect() as conn:
        found = set(conn.execute(text("SELECT DISTINCT index_name FROM information_schema.statistics WHERE table_schema = :db "
                                      "AND table_name = 'InventoryTransaction'"), {"db": name}).scalars().all())
    engine.dispose()
    return found


def summary_columns(url, name):
    return view_columns(url, name, "vw_inventory_summary")


LEDGER = ["trg_inventory_transaction_no_delete", "trg_inventory_transaction_no_update"]
RECEIVING = ["trg_inventory_batch_lineage_ins", "trg_inventory_batch_lineage_upd",
             "trg_receipt_item_check_ins", "trg_receipt_item_check_upd"]
MOVEMENT = "trg_inventory_transaction_validate"


def test_each_migration_can_be_undone_and_redone_one_step_at_a_time(scratch):
    url = scratch[FROM_ALEMBIC]
    config = alembic_config(url)
    command.upgrade(config, "head")
    complete = snapshot(url, FROM_ALEMBIC)
    triggers, routines, body = schema_objects(url, FROM_ALEMBIC)
    assert triggers == sorted(RECEIVING + LEDGER + [MOVEMENT])
    assert routines == ["sp_check_batch_lineage", "sp_check_receipt_line", "sp_dispense_fefo"]
    assert "FOR UPDATE" in body and "RECEIPT movement" in body

    command.downgrade(config, "0008")  # undoes the ledger indexes
    assert transaction_indexes(url, FROM_ALEMBIC) == {"ix_txn_batch_time", "ix_txn_type_time", "ix_txn_rx", "fk_txn_employee"} | {"PRIMARY"}
    command.upgrade(config, "head")
    assert "ix_txn_time" in transaction_indexes(url, FROM_ALEMBIC)

    command.downgrade(config, "0007")  # undoes BelowReorderPoint
    assert "BelowReorderPoint" not in view_columns(url, FROM_ALEMBIC, "vw_reorder_suggestion")
    command.upgrade(config, "head")
    assert "BelowReorderPoint" in view_columns(url, FROM_ALEMBIC, "vw_reorder_suggestion")

    command.downgrade(config, "0006")  # undoes the reporting views
    views = views_of(url, FROM_ALEMBIC)
    assert "vw_reorder_suggestion" not in views and "vw_po_line_status" not in views
    assert "PackagesOutstanding" not in view_columns(url, FROM_ALEMBIC, "vw_po_status")  # per line again

    command.downgrade(config, "0005")  # undoes the usable-stock columns
    assert "UsableQuantity" not in summary_columns(url, FROM_ALEMBIC)
    command.upgrade(config, "head")
    assert "UsableQuantity" in summary_columns(url, FROM_ALEMBIC)

    command.downgrade(config, "0004")  # undoes the FEFO queue and the dispense procedure
    triggers, routines, body = schema_objects(url, FROM_ALEMBIC)
    assert routines == ["sp_check_batch_lineage", "sp_check_receipt_line"]
    assert "vw_fefo_queue" not in views_of(url, FROM_ALEMBIC)

    command.downgrade(config, "0003")  # undoes the receiving rules
    triggers, routines, body = schema_objects(url, FROM_ALEMBIC)
    assert triggers == sorted(LEDGER + [MOVEMENT]) and routines == []
    assert "FOR UPDATE" in body and "RECEIPT movement" not in body

    command.downgrade(config, "0002")  # undoes the append-only ledger
    triggers, routines, body = schema_objects(url, FROM_ALEMBIC)
    assert triggers == [MOVEMENT] and "FOR UPDATE" in body

    command.downgrade(config, "0001")  # undoes the locking trigger
    triggers, routines, body = schema_objects(url, FROM_ALEMBIC)
    assert triggers == [MOVEMENT] and "FOR UPDATE" not in body

    command.upgrade(config, "head")
    assert snapshot(url, FROM_ALEMBIC) == complete


def test_the_receiving_rules_are_not_installed_over_data_that_already_breaks_them(scratch):
    """Over-received data in the database: the migration stops before changing anything."""
    url = scratch[FROM_ALEMBIC]
    config = alembic_config(url)
    command.downgrade(config, "base")
    command.upgrade(config, "0003")
    _, converted = validate_and_convert(to_frames(valid_rows()))
    engine = create_engine(url)
    load(engine, build_rows(converted))
    with engine.begin() as conn:  # allowed before the rules exist: 11 packages received of 10 ordered
        conn.execute(text("UPDATE ReceiptItem SET PackagesReceived = 11 WHERE ReceiptItemID = 'RCI000001'"))

    with pytest.raises(RuntimeError, match="received beyond the packages ordered"):
        command.upgrade(config, "head")
    triggers, routines, _ = schema_objects(url, FROM_ALEMBIC)
    assert routines == [] and not set(RECEIVING) & set(triggers)  # nothing was installed
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0003"

    with engine.begin() as conn:
        conn.execute(text("UPDATE ReceiptItem SET PackagesReceived = 10 WHERE ReceiptItemID = 'RCI000001'"))
    command.upgrade(config, "head")  # with the data corrected it installs
    assert schema_objects(url, FROM_ALEMBIC)[1] == ["sp_check_batch_lineage", "sp_check_receipt_line", "sp_dispense_fefo"]
    engine.dispose()
