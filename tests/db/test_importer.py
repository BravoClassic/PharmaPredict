"""The workbook importer: loads once, changes nothing the second time, and is all or nothing.

Each test gets its own empty database (pharmapredict_imp_test) built by the migration and loaded
with the small valid workbook of tests/etl. Needs permission to create pharmapredict_* databases.
"""
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from alembic import command
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "etl"))
from etl_support import ROOT, to_frames, valid_rows  # noqa: E402

from db_support import alembic_config  # noqa: E402
from workbook_etl.load import LoadFailed, ReconciliationFailed, build_rows, load, plan_load  # noqa: E402
from workbook_etl.mapping import LOAD_ORDER  # noqa: E402
from workbook_etl.reconcile import FAIL, OK, _foreign_keys, reconcile, render_markdown  # noqa: E402
from workbook_etl.validate import validate_and_convert  # noqa: E402

DB = "pharmapredict_imp_test"
D = datetime


@pytest.fixture
def target(engine):
    """An empty database with the schema, and an engine for it."""
    try:
        with engine.begin() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {DB}"))
            conn.execute(text(f"CREATE DATABASE {DB} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"))
    except DBAPIError:
        pytest.skip("the database user cannot create pharmapredict_* databases")
    url = engine.url.set(database=DB)
    command.upgrade(alembic_config(url), "head")
    eng = create_engine(url)
    yield eng
    eng.dispose()
    with engine.begin() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {DB}"))


def rows_for(workbook_rows):
    report, converted = validate_and_convert(to_frames(workbook_rows))
    assert report.accepted, report.summary_lines()
    return build_rows(converted)


def counts(eng) -> dict:
    with eng.connect() as conn:
        return {t: conn.scalar(text(f"SELECT COUNT(*) FROM {t}")) for t in LOAD_ORDER}


EXPECTED = {"Manufacturer": 2, "Medication": 2, "Pharmacy": 1, "PharmacyMedication": 2, "Supplier": 2,
            "Employee": 2, "PurchaseOrder": 2, "PurchaseOrderItem": 3, "Receipt": 1, "ReceiptItem": 1,
            "InventoryBatch": 2, "InventoryTransaction": 3, "ScenarioMetadata": 1}


def test_first_load_fills_every_table(target):
    result = load(target, rows_for(valid_rows()))
    assert result.applied
    assert counts(target) == EXPECTED
    assert {t: p.inserted for t, p in result.plan.tables.items()} == EXPECTED


def test_loaded_values_are_exact(target):
    load(target, rows_for(valid_rows()))
    with target.connect() as conn:
        assert conn.execute(text("SELECT ManufacturerID, ManufacturerName FROM Manufacturer ORDER BY 1")).all() == \
            [(1, "Acme"), (2, "Beta")]  # alphabetical, so the ids are always the same
        assert conn.scalar(text("SELECT DisplayName FROM Medication WHERE MedicationID = 'MED001'")) == "Amoxicillin 500 mg"
        assert dict(conn.execute(text("SELECT BatchID, SourceType FROM InventoryBatch")).all()) == \
            {"BAT00001": "OPENING", "BAT00002": "RECEIPT"}
        assert str(conn.scalar(text("SELECT UnitCost FROM PurchaseOrderItem WHERE POItemID = 'POI000001'"))) == "1.2500"
        assert conn.scalar(text("SELECT ReceiptTimestamp FROM Receipt")) == D(2015, 11, 4, 10, 20)
        assert conn.scalar(text("SELECT PurchaseOrderID FROM ReceiptItem")) == "PO00001"  # taken from the receipt
        assert conn.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = 'BAT00001'")) == 70


def test_second_run_changes_nothing(target):
    rows = rows_for(valid_rows())
    load(target, rows)
    again = load(target, rows)
    assert again.applied
    assert all(p.inserted == 0 and len(p.new) == 0 for p in again.plan.tables.values())
    assert {t: p.unchanged for t, p in again.plan.tables.items()} == EXPECTED
    assert counts(target) == EXPECTED


def test_dry_run_writes_nothing(target):
    result = load(target, rows_for(valid_rows()), dry_run=True)
    assert not result.applied
    assert {t: len(p.new) for t, p in result.plan.tables.items()} == EXPECTED
    assert sum(counts(target).values()) == 0


def test_a_row_with_different_values_stops_the_load(target):
    rows = rows_for(valid_rows())
    load(target, rows)
    with target.begin() as conn:
        conn.execute(text("UPDATE Medication SET Strength = '999 mg' WHERE MedicationID = 'MED001'"))
        conn.execute(text("DELETE FROM ScenarioMetadata"))  # a missing row that would otherwise be inserted
    result = load(target, rows)
    assert not result.applied
    assert [(c.table, c.key, c.differences) for c in result.plan.conflicts] == \
        [("Medication", ("MED001",), [("Strength", "500 mg", "999 mg")])]
    assert counts(target)["ScenarioMetadata"] == 0  # not inserted


def test_rows_only_in_the_database_are_reported_and_left_alone(target):
    rows = rows_for(valid_rows())
    load(target, rows)
    with target.begin() as conn:
        conn.execute(text("INSERT INTO Employee (EmployeeID, FirstName, LastName, Role) VALUES ('EMP999', 'X', 'Y', 'Z')"))
    result = load(target, rows)
    assert result.applied and result.plan.tables["Employee"].extra_in_database == 1
    assert counts(target)["Employee"] == 3


def test_a_database_error_rolls_back_everything(target):
    with target.begin() as conn:
        conn.execute(text("ALTER TABLE InventoryTransaction ADD CONSTRAINT ck_sabotage CHECK (QuantityChange < 60)"))
    with pytest.raises(LoadFailed) as info:
        load(target, rows_for(valid_rows()))
    assert "TXN0000001" in str(info.value) and "ck_sabotage" in str(info.value)  # the opening balance of 100
    assert sum(counts(target).values()) == 0  # nothing from the earlier tables stayed


def test_movements_with_the_same_time_are_loaded_in_id_order(target):
    """Same lot and same instant: +50 (id ...4) must go in before -120 (id ...5), or the balance dips below 0."""
    workbook = valid_rows()
    stamp = D(2015, 11, 6, 9, 0)
    workbook["Inventory_Transaction"] += [
        dict(Transaction_ID="TXN0000005", Batch_ID="BAT00001", Transaction_Type="DISPENSE", Quantity_Change=-120,
             Transaction_Timestamp=stamp, Rx_Number="RX2", Employee_ID="EMP001"),  # listed first on purpose
        dict(Transaction_ID="TXN0000004", Batch_ID="BAT00001", Transaction_Type="ADJUSTMENT_POS", Quantity_Change=50,
             Transaction_Timestamp=stamp, Rx_Number=None, Employee_ID="EMP001"),
    ]
    load(target, rows_for(workbook))
    with target.connect() as conn:
        assert conn.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID = 'BAT00001'")) == 0


def test_a_conflict_in_a_manufacturer_name_ignores_case(target):
    """The database compares names ignoring case, so 'ACME' is the same manufacturer as 'Acme'."""
    rows = rows_for(valid_rows())
    load(target, rows)
    with target.begin() as conn:
        conn.execute(text("UPDATE Medication SET ManufacturerID = 2 WHERE MedicationID = 'MED001'"))
    result = load(target, rows)
    assert [c.table for c in result.plan.conflicts] == ["Medication"]
    assert result.plan.conflicts[0].differences == [("Manufacturer", "Acme", "Beta")]


# ------------------------------------------------------------------------------ reconciliation
def converted_for(workbook_rows):
    report, converted = validate_and_convert(to_frames(workbook_rows))
    assert report.accepted
    return converted


def loaded_with_verification(target, workbook_rows):
    converted = converted_for(workbook_rows)
    return load(target, build_rows(converted), verify=lambda conn, plan: reconcile(conn, converted, plan))


def test_a_correct_load_reconciles_on_every_point(target):
    result = loaded_with_verification(target, valid_rows())
    v = result.verification
    assert result.applied and v.ok, v.failures
    assert [r.table for r in v.tables] == LOAD_ORDER and all(r.status == OK for r in v.tables)
    assert len(v.foreign_keys) == 20 and all(r.orphans == 0 for r in v.foreign_keys)
    ledger = {r.code: (r.workbook_rows, r.database_rows, r.workbook_sum, r.database_sum) for r in v.ledger}
    assert ledger == {"OPENING_BALANCE": (1, 1, 100, 100), "RECEIPT": (1, 1, 50, 50), "DISPENSE": (1, 1, -30, -30)}
    checks = {c.name.split(" (")[0].split(" equals")[0]: c for c in v.checks}
    assert len(v.checks) == 5 and all(c.status == OK for c in v.checks)
    value = next(c for c in v.checks if c.name.startswith("Total inventory value"))
    assert value.expected == value.actual == "132.5000"  # (100 - 30) x 1.00 + 50 x 1.25


def test_reconciling_again_after_a_second_run_also_passes(target):
    loaded_with_verification(target, valid_rows())
    again = loaded_with_verification(target, valid_rows())
    assert again.verification.ok
    assert all(r.inserted == 0 and r.unchanged == r.in_workbook for r in again.verification.tables)


def test_a_mismatch_after_loading_rolls_everything_back(target):
    """The balance view is made wrong on purpose. The data is fine, so only the check can notice."""
    with target.begin() as conn:
        conn.execute(text("CREATE OR REPLACE VIEW vw_batch_balance AS SELECT BatchID, MedicationID, PharmacyID, "
                          "LotNumber, ExpirationDate, UnitCost, 0 AS QuantityOnHand, 0 AS InventoryValue FROM InventoryBatch"))
    with pytest.raises(ReconciliationFailed) as info:
        loaded_with_verification(target, valid_rows())
    failures = info.value.verification.failures
    assert any("Balance of every lot" in f for f in failures)
    assert any("Total inventory value" in f for f in failures)
    assert sum(counts(target).values()) == 0  # nothing was committed


def test_reconcile_notices_each_kind_of_difference(target):
    """Load the real data, then compare it with a workbook that differs in four ways."""
    converted = converted_for(valid_rows())
    rows = build_rows(converted)
    load(target, rows)
    tampered = {name: frame.copy() for name, frame in converted.items()}
    tampered["Inventory_Transaction"].loc[2, "Quantity_Change"] = -31  # another quantity
    tampered["Inventory_Transaction"].loc[2, "Transaction_Timestamp"] = D(2015, 11, 7, 9, 0)  # a later last movement
    tampered["Inventory_Batch"].loc[0, "Receipt_Item_ID"] = "RCI000001"  # an opening lot that is not opening
    with target.connect() as conn:
        failures = reconcile(conn, tampered, plan_load(conn, rows)).failures
    assert "ledger type DISPENSE" in failures
    for text_in_name in ("Balance of every lot", "Total inventory value", "Lots by origin", "Reference clock"):
        assert any(text_in_name in f for f in failures), (text_in_name, failures)


def test_orphans_are_counted(target):
    load(target, rows_for(valid_rows()))
    with target.begin() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        conn.execute(text("INSERT INTO PurchaseOrderItem (POItemID, PurchaseOrderID, LineNumber, MedicationID, "
                          "PackagesOrdered, PackageSize, UnitCost) VALUES ('ZORPHAN', 'NO_SUCH_PO', 9, 'MED001', 1, 1, 1)"))
        rows = _foreign_keys(conn)
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        conn.rollback()
    broken = [r for r in rows if r.status == FAIL]
    assert [(r.name, r.orphans) for r in broken] == [("fk_poi_order", 1)]


def test_extra_lots_make_the_ledger_comparison_be_skipped_with_a_reason(target):
    load(target, rows_for(valid_rows()))
    with target.begin() as conn:
        conn.execute(text("INSERT INTO InventoryBatch (BatchID, MedicationID, SupplierID, PharmacyID, LotNumber, "
                          "DateReceived, ExpirationDate, UnitCost) VALUES ('BAT99999', 'MED001', 'SUP001', 'LOC001', "
                          "'LOTX', '2015-10-19', '2017-01-01', 1)"))
    result = loaded_with_verification(target, valid_rows())
    v = result.verification
    assert v.ok and v.ledger == [] and v.checks == []
    assert "InventoryBatch: 1" in v.skipped_reason


def test_the_markdown_report_states_the_result_and_the_numbers(target):
    v = loaded_with_verification(target, valid_rows()).verification
    meta = {"workbook": "wb.xlsx", "sha256": "abc", "server_version": "8.4", "database": DB, "warnings": []}
    document = render_markdown(v, meta)
    assert "**Result:** RECONCILED" in document and "`abc`" in document
    assert "| **Total** | 24 | 24 | 0 | 0 | 24 |" in document
    assert document.count("| ok |") >= 13 + 20 + 3 + 5
    v.tables[0].inserted = 0  # break one count
    assert "FAILED" in render_markdown(v, meta)


# ------------------------------------------------------------------------------ command line
def run_cli(target, workbook_path, *extra):
    env = {"DATABASE_URL": target.url.render_as_string(hide_password=False), "PATH": "/usr/bin:/bin"}
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "import_workbook.py"), "--workbook",
                           str(workbook_path), *extra], capture_output=True, text=True, cwd=ROOT, env=env)


def write_workbook(path, workbook_rows):
    with pd.ExcelWriter(path) as writer:
        for name, frame in to_frames(workbook_rows).items():
            frame.to_excel(writer, sheet_name=name, index=False)


def test_command_line_loads_then_reports_nothing_to_do(target, tmp_path):
    path = tmp_path / "wb.xlsx"
    write_workbook(path, valid_rows())
    first = run_cli(target, path)
    assert first.returncode == 0 and "RESULT: LOADED. 24 row(s) inserted and reconciled" in first.stdout, first.stdout + first.stderr
    second = run_cli(target, path)
    assert second.returncode == 0 and "RESULT: NOTHING TO DO" in second.stdout
    assert counts(target) == EXPECTED


def test_command_line_writes_the_reconciliation_report(target, tmp_path):
    path, out = tmp_path / "wb.xlsx", tmp_path / "report.md"
    write_workbook(path, valid_rows())
    result = run_cli(target, path, "--report", str(out))
    assert result.returncode == 0 and "reconciled with the workbook" in result.stdout, result.stdout + result.stderr
    document = out.read_text()
    assert "RECONCILED" in document and "## 2. Foreign keys (20)" in document


def test_command_line_refuses_a_report_for_a_dry_run(target, tmp_path):
    path = tmp_path / "wb.xlsx"
    write_workbook(path, valid_rows())
    result = run_cli(target, path, "--dry-run", "--report", str(tmp_path / "r.md"))
    assert result.returncode == 2 and "--report needs a real run" in result.stderr


def test_command_line_rejects_a_bad_workbook_without_loading(target, tmp_path):
    workbook = valid_rows()
    workbook["Medication"][0]["Package_Size"] = 0  # breaks V-13
    path = tmp_path / "bad.xlsx"
    write_workbook(path, workbook)
    result = run_cli(target, path)
    assert result.returncode == 1 and "RESULT: REJECTED" in result.stdout
    assert sum(counts(target).values()) == 0


def test_command_line_dry_run(target, tmp_path):
    path = tmp_path / "wb.xlsx"
    write_workbook(path, valid_rows())
    result = run_cli(target, path, "--dry-run")
    assert result.returncode == 0 and "RESULT: DRY RUN. 24 row(s) would be inserted." in result.stdout
    assert sum(counts(target).values()) == 0
