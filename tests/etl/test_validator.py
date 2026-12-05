"""The workbook validator: every rule of docs/ETL_SPEC.md must catch what it is meant to catch."""
import copy
import subprocess
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from etl_support import ROOT, to_frames
from workbook_etl.convert import convert_value
from workbook_etl.mapping import SHEETS, Col, MONEY
from workbook_etl.report import RULES
from workbook_etl.validate import validate_frames

D = datetime
WORKBOOK = ROOT / "data" / "Hinkle_Pharmacy_Synthetic_Dataset.xlsx"


def validate(rows):
    return validate_frames(to_frames(rows))


def rules_of(report):
    return {i.rule for i in report.issues}


# ------------------------------------------------------------------ the valid workbook
def test_the_valid_workbook_is_accepted(rows):
    report = validate(rows)
    assert report.accepted, report.summary_lines()
    assert [i.rule for i in report.issues] == ["W-03", "W-03"]  # the two open order lines
    assert report.rows["Medication"] == 2


# ------------------------------------------------------- one mutation per rule
def put(sheet, index, column, value):
    def change(rows):
        rows[sheet][index][column] = value
    return change


def add_row(sheet, **values):
    def change(rows):
        record = dict(rows[sheet][0])
        record.update(values)
        rows[sheet].append(record)
    return change


def delete_row(sheet, index):
    def change(rows):
        del rows[sheet][index]
    return change


def several(*changes):
    def change(rows):
        for c in changes:
            c(rows)
    return change


REJECT_CASES = {
    # file contract
    "V-01 missing sheet": ("V-01", lambda rows: rows.pop("Receipt")),
    "V-03 empty sheet": ("V-03", lambda rows: rows.update(Medication=[])),
    # cells
    "V-10 empty required value": ("V-10", put("Employee", 0, "Role", None)),
    "V-11 text too long": ("V-11", put("Medication", 0, "Generic_Name", "x" * 101)),
    "V-12 text in an integer column": ("V-12", put("Medication", 0, "Package_Size", "abc")),
    "V-12 fraction in an integer column": ("V-12", put("Medication", 0, "Package_Size", 2.5)),
    "V-12 time of day in a date column": ("V-12", put("Purchase_Order", 0, "Order_Date", D(2015, 11, 3, 10, 0))),
    "V-12 text in a money column": ("V-12", put("Purchase_Order_Item", 0, "Unit_Cost", "cheap")),
    "V-12 text in a timestamp column": ("V-12", put("Receipt", 0, "Receipt_Timestamp", "yesterday")),
    "V-13 package size zero": ("V-13", put("Medication", 0, "Package_Size", 0)),
    "V-13 quantity zero": ("V-13", put("Inventory_Transaction", 0, "Quantity_Change", 0)),
    "V-13 negative cost": ("V-13", put("Purchase_Order_Item", 0, "Unit_Cost", -1.0)),
    "V-13 negative reorder point": ("V-13", put("Medication", 0, "Reorder_Point", -1)),
    "V-14 unit in the wrong case": ("V-14", put("Medication", 0, "Inventory_UOM", "capsule")),
    "V-14 unknown transaction type": ("V-14", put("Inventory_Transaction", 0, "Transaction_Type", "FOO")),
    "V-14 state with three letters": ("V-14", put("Supplier", 0, "State", "ALA")),
    # keys
    "V-20 repeated primary key": ("V-20", put("Medication", 1, "Medication_ID", "MED001")),
    "V-20 empty primary key": ("V-20", put("Employee", 0, "Employee_ID", None)),
    "V-21 repeated NDC": ("V-21", put("Medication", 1, "NDC_Number", "SYN-1")),
    "V-21 repeated lot number": ("V-21", put("Inventory_Batch", 1, "Lot_Number", "LOT1")),
    "V-21 repeated receipt item in lots": ("V-21", put("Inventory_Batch", 0, "Receipt_Item_ID", "RCI000001")),
    "V-21 repeated order line number": ("V-21", put("Purchase_Order_Item", 1, "Line_Number", 1)),
    "V-21 repeated medication in an order": ("V-21", put("Purchase_Order_Item", 1, "Medication_ID", "MED001")),
    "V-21 manufacturer differing by case": ("V-21", put("Medication", 1, "Manufacturer", "ACME")),
    "V-22 unknown supplier": ("V-22", put("Purchase_Order", 0, "Supplier_ID", "SUPX")),
    "V-22 unknown employee in the ledger": ("V-22", put("Inventory_Transaction", 0, "Employee_ID", "EMPX")),
    "V-22 unknown receipt item in a lot": ("V-22", put("Inventory_Batch", 0, "Receipt_Item_ID", "RCIX")),
    "V-23 two locations": ("V-23", add_row("Pharmacy_Location", Location_ID="LOC002")),
    # business rules
    "V-30 expected before ordered": ("V-30", put("Purchase_Order", 0, "Expected_Date", D(2015, 11, 1))),
    "V-31 expires on the day received": ("V-31", put("Inventory_Batch", 0, "Expiration_Date", D(2015, 10, 19))),
    "V-32 line of another order": ("V-32", put("Receipt_Item", 0, "PO_Item_ID", "POI000003")),
    "V-33 lot cost differs from the order line": ("V-33", put("Inventory_Batch", 1, "Unit_Cost", 9.99)),
    "V-33 lot supplier differs from the order": ("V-33", put("Inventory_Batch", 1, "Supplier_ID", "SUP002")),
    "V-33 lot medication differs from the line": ("V-33", put("Inventory_Batch", 1, "Medication_ID", "MED002")),
    "V-33 lot date differs from the receipt": ("V-33", put("Inventory_Batch", 1, "Date_Received", D(2015, 11, 5))),
    "V-34 wrong receipt quantity": ("V-34", put("Inventory_Transaction", 1, "Quantity_Change", 40)),
    "V-34 missing RECEIPT movement": ("V-34", delete_row("Inventory_Transaction", 1)),
    "V-34 receipt item creates two lots": ("V-34", add_row("Inventory_Batch", Batch_ID="BAT00003", Lot_Number="LOT3", Receipt_Item_ID="RCI000001")),
    "V-35 more received than ordered": ("V-35", put("Receipt_Item", 0, "Packages_Received", 11)),
    "V-36 opening lot without opening movement": ("V-36", delete_row("Inventory_Transaction", 0)),
    "V-36 received lot with an opening movement": ("V-36", add_row("Inventory_Transaction", Transaction_ID="TXN0000004", Batch_ID="BAT00002", Transaction_Type="OPENING_BALANCE", Quantity_Change=5)),
    # ledger
    "V-40 negative receipt": ("V-40", put("Inventory_Transaction", 1, "Quantity_Change", -50)),
    "V-41 dispense without Rx": ("V-41", put("Inventory_Transaction", 2, "Rx_Number", None)),
    "V-41 receipt with an Rx": ("V-41", put("Inventory_Transaction", 1, "Rx_Number", "RX9")),
    "V-42 dispense after expiry": ("V-42", put("Inventory_Transaction", 2, "Transaction_Timestamp", D(2017, 1, 2))),
    "V-43 movement before the lot existed": ("V-43", put("Inventory_Transaction", 2, "Transaction_Timestamp", D(2015, 10, 1))),
    "V-44 balance goes negative": ("V-44", put("Inventory_Transaction", 2, "Quantity_Change", -150)),
}


@pytest.mark.parametrize("rule,change", REJECT_CASES.values(), ids=REJECT_CASES.keys())
def test_damaged_data_is_rejected(rows, rule, change):
    change(rows)
    report = validate(rows)
    assert rule in rules_of(report)
    assert not report.accepted


def test_a_missing_column_is_a_contract_error(rows):
    frames = to_frames(rows)
    del frames["Purchase_Order_Item"]["Unit_Cost"]
    report = validate_frames(frames)
    assert [(i.rule, i.column) for i in report.issues] == [("V-01", "Unit_Cost")]


def test_an_extra_column_is_only_a_warning(rows):
    frames = to_frames(rows)
    frames["Employee"]["Notes"] = "x"
    report = validate_frames(frames)
    assert report.accepted
    assert "V-02" in rules_of(report)


def test_cost_with_too_many_decimals_is_rounded_with_a_warning(rows):
    put("Purchase_Order_Item", 2, "Unit_Cost", 1.23456)(rows)  # the open line, no lot depends on it
    report = validate(rows)
    assert report.accepted
    assert "W-02" in rules_of(report)


def test_a_lot_expired_with_stock_is_a_warning(rows):
    several(put("Inventory_Batch", 0, "Expiration_Date", D(2015, 11, 2)),
            put("Inventory_Transaction", 2, "Transaction_Timestamp", D(2015, 10, 25, 9, 0)))(rows)
    report = validate(rows)
    assert report.accepted
    assert "W-04" in rules_of(report)


def test_every_rule_has_a_test():
    covered = {rule for rule, _ in REJECT_CASES.values()} | {"V-02", "W-02", "W-03", "W-04"}
    assert covered == set(RULES)


# ----------------------------------------------------------- reporting details
def test_issues_carry_the_excel_row_number(rows):
    put("Employee", 1, "Role", None)(rows)  # second data row = Excel row 3
    issue = validate(rows).issues[0] if validate(rows).issues[0].rule != "W-03" else validate(rows).issues[1]
    assert (issue.rule, issue.sheet, issue.row, issue.column) == ("V-10", "Employee", 3, "Role")


def test_all_problems_are_reported_not_only_the_first(rows):
    several(put("Employee", 0, "Role", None), put("Medication", 0, "Package_Size", 0),
            put("Purchase_Order", 0, "Supplier_ID", "SUPX"))(rows)
    assert {"V-10", "V-13", "V-22"} <= rules_of(validate(rows))


def test_ties_in_time_are_ordered_by_id_when_replaying_the_ledger(rows):
    """Two movements of one lot at the same instant: the receipt id sorts first, so no false negative."""
    rows["Inventory_Transaction"] += [
        dict(Transaction_ID="TXN0000004", Batch_ID="BAT00001", Transaction_Type="DISPENSE", Quantity_Change=-70,
             Transaction_Timestamp=D(2015, 11, 6, 9, 0), Rx_Number="RX2", Employee_ID="EMP001"),
        dict(Transaction_ID="TXN0000005", Batch_ID="BAT00001", Transaction_Type="ADJUSTMENT_POS", Quantity_Change=10,
             Transaction_Timestamp=D(2015, 11, 6, 9, 0), Rx_Number=None, Employee_ID="EMP001"),
    ]
    # id ...004 (-70) runs before ...005 (+10): balance 100 - 30 - 70 = 0, then +10. Never negative.
    assert validate(rows).accepted


# ------------------------------------------------------------------ conversions
@pytest.mark.parametrize("raw,expected,rounded", [
    (1.25, Decimal("1.2500"), False),
    (0.0592, Decimal("0.0592"), False),
    (329.7861, Decimal("329.7861"), False),
    (1.23456, Decimal("1.2346"), True),
    (3, Decimal("3.0000"), False),
])
def test_money_is_read_as_written_and_rounded_half_up(raw, expected, rounded):
    value, error, was_rounded = convert_value(Col("Unit_Cost", "UnitCost", MONEY), raw)
    assert (value, error, was_rounded) == (expected, None, rounded)


# ------------------------------------------------------------- the real workbook
@pytest.mark.skipif(not WORKBOOK.exists(), reason="the workbook is not in data/")
class TestRealWorkbook:
    @pytest.fixture(scope="class")
    def frames(self):
        return pd.read_excel(WORKBOOK, sheet_name=None, dtype=object)

    def test_the_workbook_is_accepted_with_only_the_two_open_lines(self, frames):
        report = validate_frames(copy.deepcopy(frames))
        assert report.accepted, report.summary_lines()
        assert sorted(i.rule for i in report.issues) == ["W-03", "W-03"]
        assert report.rows["Inventory_Transaction"] == 93197

    def test_a_damaged_cell_is_reported_at_its_excel_row(self, frames):
        damaged = copy.deepcopy(frames)
        damaged["Receipt_Item"].loc[4, "PO_Item_ID"] = "POI_NOT_THERE"  # fifth data row = Excel row 6
        report = validate_frames(damaged)
        hits = [i for i in report.issues if i.rule == "V-22" and i.sheet == "Receipt_Item"]
        assert [(i.row, i.column, i.value) for i in hits] == [(6, "PO_Item_ID", "POI_NOT_THERE")]


# ------------------------------------------------------------------ command line
def run_cli(workbook: Path, *extra):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate_workbook.py"), "--workbook", str(workbook), *extra],
        capture_output=True, text=True, cwd=ROOT)


def test_command_line_exit_codes_and_csv(rows, tmp_path):
    good = tmp_path / "good.xlsx"
    with pd.ExcelWriter(good) as writer:
        for name, frame in to_frames(rows).items():
            frame.to_excel(writer, sheet_name=name, index=False)
    result = run_cli(good)
    assert result.returncode == 0 and "RESULT: ACCEPTED" in result.stdout

    put("Medication", 0, "Package_Size", 0)(rows)
    bad = tmp_path / "bad.xlsx"
    with pd.ExcelWriter(bad) as writer:
        for name, frame in to_frames(rows).items():
            frame.to_excel(writer, sheet_name=name, index=False)
    issues = tmp_path / "issues.csv"
    result = run_cli(bad, "--issues-csv", str(issues))
    assert result.returncode == 1 and "RESULT: REJECTED" in result.stdout
    assert "V-13" in issues.read_text()


def test_command_line_reports_a_missing_file(tmp_path):
    result = run_cli(tmp_path / "nothing.xlsx")
    assert result.returncode == 1 and "the file does not exist" in result.stdout
