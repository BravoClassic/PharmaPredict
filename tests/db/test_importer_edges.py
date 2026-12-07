"""Importer edge cases (TEST-02): damaged files, badly typed Excel cells, interrupted or repeated loads,
rollback at every stage, two importers at once, and a database the application has already used.

The validation rules themselves are tested one by one in tests/etl/test_validator.py and the basic
load/repeat/rollback behaviour in test_importer.py; this file goes through real .xlsx files and a real
database. Each test gets its own database (see the `target` fixture of test_importer.py).
"""
import threading

import openpyxl
import pytest
from sqlalchemy import text

from test_importer import EXPECTED, counts, rows_for, run_cli, target, write_workbook  # noqa: F401  (target is a fixture)
from etl_support import to_frames, valid_rows  # importing test_importer put tests/etl on the path
from workbook_etl.load import LoadFailed, build_rows, load
from workbook_etl.mapping import LOAD_ORDER
from workbook_etl.reconcile import reconcile
from workbook_etl.validate import load_validated, validate_and_convert


def empty(eng):
    return sum(counts(eng).values()) == 0


# ---------------------------------------------------------------- damaged files, through the command line
def test_a_file_that_is_not_an_excel_workbook_is_rejected_cleanly(target, tmp_path):
    path = tmp_path / "fake.xlsx"
    path.write_text("this is not a workbook")
    result = run_cli(target, path)
    assert result.returncode == 1 and "V-01" in result.stdout and "Traceback" not in result.stderr
    assert empty(target)


def test_a_missing_file_is_rejected_cleanly(target, tmp_path):
    result = run_cli(target, tmp_path / "nope.xlsx")
    assert result.returncode == 1 and "the file does not exist" in result.stdout and "Traceback" not in result.stderr
    assert empty(target)


def test_a_workbook_without_one_sheet_is_rejected_and_nothing_is_loaded(target, tmp_path):
    rows = valid_rows()
    del rows["Receipt"]
    path = tmp_path / "missing_sheet.xlsx"
    write_workbook(path, rows)
    result = run_cli(target, path)
    assert result.returncode == 1 and "V-01" in result.stdout
    assert empty(target)


# ---------------------------------------------------------------- how Excel cells are read
def accepted_after(tmp_path, change):
    path = tmp_path / "wb.xlsx"
    write_workbook(path, valid_rows())
    book = openpyxl.load_workbook(path)
    change(book)
    book.save(path)
    report, converted = load_validated(path)
    return report, converted


def issues(report):
    return [(i.rule, i.sheet, i.row) for i in report.issues if i.rule != "W-03"]  # W-03: the two open order lines


def test_blank_rows_at_the_end_of_a_sheet_are_ignored(tmp_path):
    report, _ = accepted_after(tmp_path, lambda wb: wb["Medication"].append([None] * 11))
    assert report.accepted and issues(report) == []


def test_a_blank_row_in_the_middle_is_rejected_at_its_excel_row(tmp_path):
    report, _ = accepted_after(tmp_path, lambda wb: wb["Medication"].insert_rows(2))
    assert not report.accepted
    assert {(sheet, row) for _, sheet, row in issues(report)} == {("Medication", 2)}  # empty values and an empty key, all at row 2


def test_a_whole_number_stored_as_a_decimal_is_accepted(tmp_path):
    report, converted = accepted_after(tmp_path, lambda wb: wb["Medication"].cell(2, 8, 5.0))
    assert report.accepted and issues(report) == []


def test_a_whole_number_stored_as_text_is_rejected(tmp_path):
    report, _ = accepted_after(tmp_path, lambda wb: wb["Medication"].cell(2, 8, "5"))
    assert issues(report) == [("V-12", "Medication", 2)]


def test_a_date_stored_as_text_is_rejected(tmp_path):
    report, _ = accepted_after(tmp_path, lambda wb: wb["Purchase_Order"].cell(2, 3, "2015-11-03"))
    assert issues(report) == [("V-12", "Purchase_Order", 2)]


def test_an_empty_text_cell_counts_as_empty(tmp_path):
    report, _ = accepted_after(tmp_path, lambda wb: wb["Employee"].cell(2, 4, ""))
    assert issues(report) == [("V-10", "Employee", 2)]


def test_spaces_around_a_key_are_removed_so_the_reference_still_matches(tmp_path):
    report, converted = accepted_after(tmp_path, lambda wb: wb["Medication"].cell(2, 1, " MED001 "))
    assert report.accepted
    assert converted["Medication"].iloc[0]["Medication_ID"] == "MED001"


def test_a_key_that_differs_only_by_case_does_not_match(tmp_path):
    report, _ = accepted_after(tmp_path, lambda wb: wb["Purchase_Order"].cell(2, 2, "sup001"))
    assert not report.accepted and ("V-22", "Purchase_Order", 2) in issues(report)


def test_an_empty_scenario_sheet_is_allowed_and_loads_no_scenarios(target, tmp_path):
    report, converted = accepted_after(tmp_path, lambda wb: wb["Scenario_Metadata"].delete_rows(2))
    assert report.accepted
    load(target, build_rows(converted))
    assert counts(target)["ScenarioMetadata"] == 0 and counts(target)["Medication"] == 2


# ---------------------------------------------------------------- scenario fixtures
def test_a_scenario_for_an_unknown_medication_or_a_repeated_tag_is_rejected(tmp_path):
    rows = valid_rows()
    rows["Scenario_Metadata"].append(dict(Medication_ID="MEDX", Scenario_Tag="OTHER", Scenario_Description="x"))
    rows["Scenario_Metadata"].append(dict(rows["Scenario_Metadata"][0]))  # same medication and tag
    rules = {i.rule for i in validate_and_convert(to_frames(rows))[0].issues}
    assert {"V-20", "V-22"} <= rules


# ---------------------------------------------------------------- interrupted and repeated loads
def test_a_database_that_holds_only_the_parents_is_completed_by_the_next_run(target):
    rows = rows_for(valid_rows())
    parents = {t: (r if t in ("Manufacturer", "Medication", "Pharmacy", "Supplier", "Employee") else [])
               for t, r in rows.items()}
    load(target, parents)
    assert counts(target)["Medication"] == 2 and counts(target)["InventoryTransaction"] == 0

    converted = validate_and_convert(to_frames(valid_rows()))[1]
    result = load(target, rows, verify=lambda conn, plan: reconcile(conn, converted, plan))
    assert result.applied and counts(target) == EXPECTED
    assert not any(c for c in result.plan.conflicts)
    assert result.verification.ok


@pytest.mark.parametrize("table, check", [
    ("Medication", "PackageSize > 5"),               # fails for MED001 (package of 5), the first parent
    ("PurchaseOrderItem", "PackagesOrdered < 4"),    # fails for the first order line
    ("ReceiptItem", "PackagesReceived < 10"),        # fails for the only receipt item
    ("InventoryBatch", "UnitCost > 1.1"),            # fails for the opening lot (cost 1.0)
])
def test_a_failure_in_any_table_leaves_every_table_empty(target, table, check):
    with target.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table} ADD CONSTRAINT ck_sabotage CHECK ({check})"))
    with pytest.raises(LoadFailed) as info:
        load(target, rows_for(valid_rows()))
    assert table in str(info.value) or "ck_sabotage" in str(info.value)
    assert empty(target)


def test_after_a_failed_load_the_same_load_works_once_the_cause_is_fixed(target):
    with target.begin() as conn:
        conn.execute(text("ALTER TABLE Medication ADD CONSTRAINT ck_sabotage CHECK (PackageSize > 5)"))
    rows = rows_for(valid_rows())
    with pytest.raises(LoadFailed):
        load(target, rows)
    with target.begin() as conn:
        conn.execute(text("ALTER TABLE Medication DROP CHECK ck_sabotage"))
    assert load(target, rows).applied and counts(target) == EXPECTED


# ---------------------------------------------------------------- two importers at once
def test_two_importers_running_together_leave_exactly_one_copy_of_the_data(target):
    rows = rows_for(valid_rows())
    start = threading.Barrier(2)
    outcomes = []

    def run():
        start.wait(timeout=10)
        try:
            outcomes.append(("loaded", load(target, rows).applied))
        except LoadFailed as exc:  # the other one inserted the same keys first
            outcomes.append(("refused", str(exc)[:60]))

    threads = [threading.Thread(target=run) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    assert len(outcomes) == 2 and any(kind == "loaded" for kind, _ in outcomes), outcomes
    assert counts(target) == EXPECTED  # no row twice, none missing
    assert not load(target, rows).plan.conflicts and sum(len(p.new) for p in load(target, rows).plan.tables.values()) == 0


# ---------------------------------------------------------------- a database the application already used
def test_importing_again_after_the_application_posted_movements_is_not_an_error(target, tmp_path):
    path = tmp_path / "wb.xlsx"
    write_workbook(path, valid_rows())
    assert run_cli(target, path).returncode == 0
    with target.begin() as conn:
        conn.execute(text(
            "INSERT INTO InventoryTransaction (TransactionID, BatchID, TransactionType, QuantityChange, "
            "TransactionTimestamp, RxNumber, EmployeeID) VALUES ('APP1','BAT00001','DISPENSE',-5,'2016-01-01 09:00:00','RXAPP','EMP001')"))
    again = run_cli(target, path)
    assert again.returncode == 0 and "NOTHING TO DO" in again.stdout
    assert "cannot be compared" in again.stdout  # the totals are skipped with a reason, not reported as wrong
    assert counts(target)["InventoryTransaction"] == 4  # the application's movement is untouched
