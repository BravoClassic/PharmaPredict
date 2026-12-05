"""The data dictionary generator: complete, deterministic and strict about missing docs."""
import importlib.util
from pathlib import Path

import pytest

from db_support import PRIMARY_KEYS

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "generate_data_dictionary.py"


@pytest.fixture(scope="module")
def generator():
    spec = importlib.util.spec_from_file_location("generate_data_dictionary", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def document(conn, generator):
    return generator.build_document(conn)


def test_every_table_has_its_own_section(document):
    for table in PRIMARY_KEYS:
        assert f"### {table}\n" in document


def test_every_column_appears_in_its_table(conn, generator, document):
    meta = generator.load_metadata(conn)
    tables = {t["name"] for t in meta["tables"]}
    missing = [f"{c['t']}.{c['name']}" for c in meta["columns"]
               if c["t"] in tables and f"| `{c['name']}` |" not in document]
    assert not missing


def test_the_document_is_deterministic(conn, generator, document):
    assert generator.build_document(conn) == document


def test_a_check_without_description_is_refused(conn, generator):
    conn.exec_driver_sql(
        "ALTER TABLE Employee ADD CONSTRAINT ck_undocumented CHECK (CHAR_LENGTH(Role) > 0)"
    )
    try:
        with pytest.raises(SystemExit) as info:
            generator.build_document(conn)
        assert "ck_undocumented" in str(info.value)
    finally:
        conn.exec_driver_sql("ALTER TABLE Employee DROP CHECK ck_undocumented")
