"""Alembic migrations: the baseline equals db/schema.sql and can be undone and redone.

The tests build throw-away databases named pharmapredict_mig_*, so they never touch the
working database. They need permission to create such databases (see docs/LOCAL_SETUP.md)
and are skipped without it.
"""
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from db_support import alembic_config, split_sql_script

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
    engine.dispose()
    return rows


def test_baseline_migration_equals_schema_sql(scratch):
    load_schema_sql(scratch[FROM_SQL])
    command.upgrade(alembic_config(scratch[FROM_ALEMBIC]), "head")

    expected = snapshot(scratch[FROM_SQL], FROM_SQL)
    actual = snapshot(scratch[FROM_ALEMBIC], FROM_ALEMBIC)
    assert len(expected["tables"]) == 22  # 14 tables and 8 views: guards against an empty comparison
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


def trigger_names(url, name):
    engine = create_engine(url)
    with engine.connect() as conn:
        names = conn.execute(text("SELECT trigger_name FROM information_schema.triggers "
                                  "WHERE trigger_schema = :db ORDER BY trigger_name"), {"db": name}).scalars().all()
        body = conn.scalar(text("SELECT action_statement FROM information_schema.triggers WHERE trigger_schema = :db "
                                "AND trigger_name = 'trg_inventory_transaction_validate'"), {"db": name})
    engine.dispose()
    return names, body


def test_each_migration_can_be_undone_and_redone_one_step_at_a_time(scratch):
    url = scratch[FROM_ALEMBIC]
    config = alembic_config(url)
    command.upgrade(config, "head")
    complete = snapshot(url, FROM_ALEMBIC)
    names, body = trigger_names(url, FROM_ALEMBIC)
    assert names == ["trg_inventory_transaction_no_delete", "trg_inventory_transaction_no_update",
                     "trg_inventory_transaction_validate"]
    assert "FOR UPDATE" in body

    command.downgrade(config, "0002")  # undoes the append-only ledger
    names, body = trigger_names(url, FROM_ALEMBIC)
    assert names == ["trg_inventory_transaction_validate"] and "FOR UPDATE" in body

    command.downgrade(config, "0001")  # undoes the locking trigger
    names, body = trigger_names(url, FROM_ALEMBIC)
    assert names == ["trg_inventory_transaction_validate"] and "FOR UPDATE" not in body

    command.upgrade(config, "head")
    assert snapshot(url, FROM_ALEMBIC) == complete
