"""The validation rules of docs/ETL_SPEC.md (section 5). Nothing here touches the database.

``validate_workbook(path)`` reads the file and returns a ``Report``; ``validate_frames`` does
the same for worksheets already loaded as DataFrames (used by the tests).
"""
from __future__ import annotations

import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Optional

import pandas as pd

from .convert import convert_sheet
from .mapping import (
    FOREIGN_KEYS, MAY_BE_EMPTY, SHEETS, TRANSACTION_TYPES,
)
from .report import Report


def read_workbook(path: Path) -> dict[str, pd.DataFrame]:
    return pd.read_excel(path, sheet_name=None, dtype=object)


def validate_workbook(path: Path) -> Report:
    report = Report()
    try:
        frames = read_workbook(Path(path))
    except FileNotFoundError:
        report.add("V-01", str(path), None, "", "", "the file does not exist")
        return report
    except Exception as exc:  # not an Excel file, damaged, locked
        report.add("V-01", str(path), None, "", "", f"the file cannot be read ({exc.__class__.__name__})")
        return report
    return validate_frames(frames, report)


def validate_frames(frames: dict[str, pd.DataFrame], report: Optional[Report] = None) -> Report:
    return validate_and_convert(frames, report)[0]


def load_validated(path: Path):
    """Read and validate a workbook. Returns (report, converted sheets or None)."""
    report = Report()
    try:
        frames = read_workbook(Path(path))
    except FileNotFoundError:
        report.add("V-01", str(path), None, "", "", "the file does not exist")
        return report, None
    except Exception as exc:  # not an Excel file, damaged, locked
        report.add("V-01", str(path), None, "", "", f"the file cannot be read ({exc.__class__.__name__})")
        return report, None
    return validate_and_convert(frames, report)


def validate_and_convert(frames: dict[str, pd.DataFrame], report: Optional[Report] = None):
    """Run every rule. Returns (report, converted sheets); the sheets are None when the
    file contract fails, because nothing can be converted then."""
    report = report or Report()
    if not check_contract(frames, report):
        return report, None
    converted = {name: convert_sheet(sheet, frames[name], report) for name, sheet in SHEETS.items()}
    t = {name: df.to_dict("records") for name, df in converted.items()}
    check_keys(t, report)
    check_references(t, report)
    check_business_rules(t, report)
    check_ledger(t, converted["Inventory_Transaction"], report)
    check_warnings(t, report)
    return report, converted


# ----------------------------------------------------------------- file contract
def check_contract(frames: dict[str, pd.DataFrame], report: Report) -> bool:
    """V-01, V-02, V-03. Returns False when the rest of the checks cannot run."""
    ok = True
    for name, sheet in SHEETS.items():
        if name not in frames:
            report.add("V-01", name, None, "", "", "the sheet is missing")
            ok = False
            continue
        df = frames[name]
        report.rows[name] = len(df)
        for column in sheet.source_columns:
            if column not in df.columns:
                report.add("V-01", name, None, column, "", "the column is missing")
                ok = False
        for column in df.columns:
            if column not in sheet.source_columns:
                report.add("V-02", name, None, str(column), "", "extra column, ignored")
        if len(df) == 0 and name not in MAY_BE_EMPTY:
            report.add("V-03", name, None, "", "", "the sheet has no rows")
            ok = False
    return ok


# ------------------------------------------------------------------ keys (V-20, V-21)
def _duplicates(report, rule, sheet, records, columns, what, skip_empty=True):
    seen = {}
    for rec in records:
        key = tuple(rec[c] for c in columns)
        if skip_empty and any(k is None for k in key):
            continue
        if key in seen:
            report.add(rule, sheet, rec["_row"], ", ".join(columns), " / ".join(map(str, key)),
                       f"{what} repeats row {seen[key]}")
        else:
            seen[key] = rec["_row"]


def _plain(text: str) -> str:
    """Case- and accent-insensitive form, like the database collation."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def check_keys(t, report: Report) -> None:
    for sheet in SHEETS.values():
        records = t[sheet.name]
        for rec in records:
            if any(rec[c] is None for c in sheet.key):
                report.add("V-20", sheet.name, rec["_row"], ", ".join(sheet.key), "", "primary key is empty")
        _duplicates(report, "V-20", sheet.name, records, sheet.key, "primary key")

    _duplicates(report, "V-21", "Medication", t["Medication"], ("NDC_Number",), "NDC number")
    _duplicates(report, "V-21", "Inventory_Batch", t["Inventory_Batch"], ("Lot_Number",), "lot number")
    _duplicates(report, "V-21", "Inventory_Batch", t["Inventory_Batch"], ("Receipt_Item_ID",), "receipt item")
    _duplicates(report, "V-21", "Purchase_Order_Item", t["Purchase_Order_Item"],
                ("Purchase_Order_ID", "Line_Number"), "order line number")
    _duplicates(report, "V-21", "Purchase_Order_Item", t["Purchase_Order_Item"],
                ("Purchase_Order_ID", "Medication_ID"), "medication in the order")

    first_spelling = {}
    for rec in t["Medication"]:
        name = rec["Manufacturer"]
        if name is None:
            continue
        key = _plain(name)
        if key not in first_spelling:
            first_spelling[key] = name
        elif first_spelling[key] != name:
            report.add("V-21", "Medication", rec["_row"], "Manufacturer", name,
                       f"differs only by case or accents from '{first_spelling[key]}'")

    if len(t["Pharmacy_Location"]) != 1:
        report.add("V-23", "Pharmacy_Location", None, "", len(t["Pharmacy_Location"]),
                   f"expected exactly one location, found {len(t['Pharmacy_Location'])}")


# ----------------------------------------------------------------- references (V-22)
def check_references(t, report: Report) -> None:
    for child, column, parent, parent_column in FOREIGN_KEYS:
        valid = {rec[parent_column] for rec in t[parent] if rec[parent_column] is not None}
        for rec in t[child]:
            value = rec[column]
            if value is not None and value not in valid:
                report.add("V-22", child, rec["_row"], column, value,
                           f"no matching {parent_column} in {parent}")


# ------------------------------------------------------- business rules (V-30 to V-36)
def _index(records, column):
    out = {}
    for rec in records:
        if rec[column] is not None:
            out.setdefault(rec[column], rec)
    return out


def check_business_rules(t, report: Report) -> None:
    for rec in t["Purchase_Order"]:
        if rec["Order_Date"] and rec["Expected_Date"] and rec["Expected_Date"] < rec["Order_Date"]:
            report.add("V-30", "Purchase_Order", rec["_row"], "Expected_Date", rec["Expected_Date"],
                       f"before the order date {rec['Order_Date']}")
    for rec in t["Inventory_Batch"]:
        if rec["Date_Received"] and rec["Expiration_Date"] and rec["Expiration_Date"] <= rec["Date_Received"]:
            report.add("V-31", "Inventory_Batch", rec["_row"], "Expiration_Date", rec["Expiration_Date"],
                       f"not after the date received {rec['Date_Received']}")

    pos = _index(t["Purchase_Order"], "Purchase_Order_ID")
    lines = _index(t["Purchase_Order_Item"], "PO_Item_ID")
    receipts = _index(t["Receipt"], "Receipt_ID")
    items = _index(t["Receipt_Item"], "Receipt_Item_ID")

    for rec in t["Receipt_Item"]:
        line, receipt = lines.get(rec["PO_Item_ID"]), receipts.get(rec["Receipt_ID"])
        if line and receipt and line["Purchase_Order_ID"] != receipt["Purchase_Order_ID"]:
            report.add("V-32", "Receipt_Item", rec["_row"], "PO_Item_ID", rec["PO_Item_ID"],
                       f"the line belongs to order {line['Purchase_Order_ID']}, "
                       f"the receipt to order {receipt['Purchase_Order_ID']}")

    # packages received per order line (V-35)
    received = defaultdict(int)
    for rec in t["Receipt_Item"]:
        if rec["PO_Item_ID"] is not None and rec["Packages_Received"] is not None:
            received[rec["PO_Item_ID"]] += rec["Packages_Received"]
    for rec in t["Purchase_Order_Item"]:
        got = received.get(rec["PO_Item_ID"], 0)
        if rec["Packages_Ordered"] is not None and got > rec["Packages_Ordered"]:
            report.add("V-35", "Purchase_Order_Item", rec["_row"], "PO_Item_ID", rec["PO_Item_ID"],
                       f"{got} packages received, only {rec['Packages_Ordered']} ordered")

    movements = defaultdict(list)
    for rec in t["Inventory_Transaction"]:
        movements[rec["Batch_ID"]].append(rec)

    seen_items = {}
    for lot in t["Inventory_Batch"]:
        batch_id, item_id = lot["Batch_ID"], lot["Receipt_Item_ID"]
        mine = movements.get(batch_id, [])
        receipt_rows = [m for m in mine if m["Transaction_Type"] == "RECEIPT"]
        opening_rows = [m for m in mine if m["Transaction_Type"] == "OPENING_BALANCE"]

        if item_id is None:  # opening lot
            if len(opening_rows) != 1:
                report.add("V-36", "Inventory_Batch", lot["_row"], "Batch_ID", batch_id,
                           f"opening lot has {len(opening_rows)} OPENING_BALANCE movements; expected 1")
            continue

        if opening_rows:  # received lot
            report.add("V-36", "Inventory_Batch", lot["_row"], "Batch_ID", batch_id,
                       "received lot has an OPENING_BALANCE movement")
        if item_id in seen_items:
            report.add("V-34", "Inventory_Batch", lot["_row"], "Receipt_Item_ID", item_id,
                       f"the receipt item already created the lot in row {seen_items[item_id]}")
        else:
            seen_items[item_id] = lot["_row"]

        item = items.get(item_id)
        line = lines.get(item["PO_Item_ID"]) if item else None
        receipt = receipts.get(item["Receipt_ID"]) if item else None
        order = pos.get(line["Purchase_Order_ID"]) if line else None
        if not (item and line and receipt and order):
            continue  # a missing reference is already reported by V-22

        checks = [
            ("Medication_ID", lot["Medication_ID"], line["Medication_ID"], "medication of the PO line"),
            ("Supplier_ID", lot["Supplier_ID"], order["Supplier_ID"], "supplier of the order"),
            ("Unit_Cost", lot["Unit_Cost"], line["Unit_Cost"], "cost of the PO line"),
        ]
        if receipt["Receipt_Timestamp"] is not None:
            checks.append(("Date_Received", lot["Date_Received"], receipt["Receipt_Timestamp"].date(), "date of the receipt"))
        for column, mine_value, expected, label in checks:
            if mine_value is not None and expected is not None and mine_value != expected:
                report.add("V-33", "Inventory_Batch", lot["_row"], column, mine_value,
                           f"differs from the {label} ({expected})")

        if len(receipt_rows) != 1:
            report.add("V-34", "Inventory_Batch", lot["_row"], "Batch_ID", batch_id,
                       f"received lot has {len(receipt_rows)} RECEIPT movements; expected 1")
        elif item["Packages_Received"] is not None and line["Package_Size"] is not None:
            expected_units = item["Packages_Received"] * line["Package_Size"]
            row = receipt_rows[0]
            if row["Quantity_Change"] is not None and row["Quantity_Change"] != expected_units:
                report.add("V-34", "Inventory_Transaction", row["_row"], "Quantity_Change", row["Quantity_Change"],
                           f"expected {expected_units} ({item['Packages_Received']} packages x {line['Package_Size']})")


# ------------------------------------------------------------------ ledger (V-40 to V-44)
def check_ledger(t, ledger: pd.DataFrame, report: Report) -> None:
    lots = _index(t["Inventory_Batch"], "Batch_ID")
    for rec in t["Inventory_Transaction"]:
        kind, qty, ts = rec["Transaction_Type"], rec["Quantity_Change"], rec["Transaction_Timestamp"]
        if kind in TRANSACTION_TYPES and qty not in (None, 0):
            sign = TRANSACTION_TYPES[kind]
            if (sign == "POSITIVE" and qty < 0) or (sign == "NEGATIVE" and qty > 0):
                report.add("V-40", "Inventory_Transaction", rec["_row"], "Quantity_Change", qty,
                           f"{kind} must be {sign.lower()}")
        if kind == "DISPENSE" and rec["Rx_Number"] is None:
            report.add("V-41", "Inventory_Transaction", rec["_row"], "Rx_Number", "", "a dispense needs an Rx number")
        if kind is not None and kind != "DISPENSE" and rec["Rx_Number"] is not None:
            report.add("V-41", "Inventory_Transaction", rec["_row"], "Rx_Number", rec["Rx_Number"],
                       f"{kind} must not have an Rx number")
        lot = lots.get(rec["Batch_ID"])
        if lot and ts is not None:
            if kind == "DISPENSE" and lot["Expiration_Date"] and ts.date() >= lot["Expiration_Date"]:
                report.add("V-42", "Inventory_Transaction", rec["_row"], "Transaction_Timestamp", ts,
                           f"on or after the lot expiration {lot['Expiration_Date']}")
            if lot["Date_Received"] and ts.date() < lot["Date_Received"]:
                report.add("V-43", "Inventory_Transaction", rec["_row"], "Transaction_Timestamp", ts,
                           f"before the lot was received on {lot['Date_Received']}")

    # V-44: replay each lot in load order (timestamp, then id)
    usable = ledger[ledger["Batch_ID"].isin(lots) & ledger["Quantity_Change"].notna()
                    & ledger["Transaction_Timestamp"].notna() & ledger["Transaction_ID"].notna()].copy()
    if len(usable):
        usable["Quantity_Change"] = usable["Quantity_Change"].astype(int)
        usable["Transaction_Timestamp"] = pd.to_datetime(usable["Transaction_Timestamp"])
        usable = usable.sort_values(["Transaction_Timestamp", "Transaction_ID"], kind="stable")
        usable["running"] = usable.groupby("Batch_ID")["Quantity_Change"].cumsum()
        for _, rec in usable[usable["running"] < 0].groupby("Batch_ID").head(1).iterrows():
            report.add("V-44", "Inventory_Transaction", int(rec["_row"]), "Quantity_Change", rec["Quantity_Change"],
                       f"lot {rec['Batch_ID']} balance would be {rec['running']}")


# -------------------------------------------------------------------- warnings (W-03, W-04)
def check_warnings(t, report: Report) -> None:
    with_receipt = {r["PO_Item_ID"] for r in t["Receipt_Item"]}
    for rec in t["Purchase_Order_Item"]:
        if rec["PO_Item_ID"] not in with_receipt:
            report.add("W-03", "Purchase_Order_Item", rec["_row"], "PO_Item_ID", rec["PO_Item_ID"],
                       "no receipt yet (open order)")

    stamps = [r["Transaction_Timestamp"] for r in t["Inventory_Transaction"] if r["Transaction_Timestamp"]]
    if not stamps:
        return
    reference = max(stamps).date()
    balance = defaultdict(int)
    for rec in t["Inventory_Transaction"]:
        if rec["Quantity_Change"] is not None:
            balance[rec["Batch_ID"]] += rec["Quantity_Change"]
    for lot in t["Inventory_Batch"]:
        if lot["Expiration_Date"] and lot["Expiration_Date"] <= reference and balance.get(lot["Batch_ID"], 0) > 0:
            report.add("W-04", "Inventory_Batch", lot["_row"], "Batch_ID", lot["Batch_ID"],
                       f"expired on {lot['Expiration_Date']} with {balance[lot['Batch_ID']]} units left")
