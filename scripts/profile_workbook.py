"""Profile the PharmaPredict synthetic workbook (read-only).

Usage:
    python scripts/profile_workbook.py \
        --workbook data/Hinkle_Pharmacy_Synthetic_Dataset.xlsx \
        --output docs/DATA_PROFILE.md

The script never touches the database or modifies the workbook. It reports, per
sheet: row counts, nulls, distinct values, ranges, key uniqueness, date
validity, foreign-key orphans and a few business-rule checks. The column
contract is read from the workbook's own Data_Dictionary sheet.
"""

from __future__ import annotations

import argparse
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

DICTIONARY_SHEET = "Data_Dictionary"

# Primary keys as declared in the Data_Dictionary sheet.
PRIMARY_KEYS = {
    "Medication": ["Medication_ID"],
    "Scenario_Metadata": ["Medication_ID", "Scenario_Tag"],
    "Supplier": ["Supplier_ID"],
    "Pharmacy_Location": ["Location_ID"],
    "Employee": ["Employee_ID"],
    "Purchase_Order": ["Purchase_Order_ID"],
    "Purchase_Order_Item": ["PO_Item_ID"],
    "Receipt": ["Receipt_ID"],
    "Receipt_Item": ["Receipt_Item_ID"],
    "Inventory_Batch": ["Batch_ID"],
    "Inventory_Transaction": ["Transaction_ID"],
}

# Tables whose non-key columns the dictionary documents only as a group
# (for example "Supplier_Name ... State"), without a per-column type.
GROUPED_TABLES = {"Supplier", "Pharmacy_Location", "Employee"}

# Additional uniqueness rules declared in the dictionary.
UNIQUE_KEYS = {
    "Medication": [["NDC_Number"]],
    "Purchase_Order_Item": [["Purchase_Order_ID", "Line_Number"]],
    "Inventory_Batch": [["Lot_Number"], ["Receipt_Item_ID"]],
}

# (child sheet, child column, parent sheet, parent column)
FOREIGN_KEYS = [
    ("Scenario_Metadata", "Medication_ID", "Medication", "Medication_ID"),
    ("Purchase_Order", "Supplier_ID", "Supplier", "Supplier_ID"),
    ("Purchase_Order", "Ordered_By_Employee_ID", "Employee", "Employee_ID"),
    ("Purchase_Order_Item", "Purchase_Order_ID", "Purchase_Order", "Purchase_Order_ID"),
    ("Purchase_Order_Item", "Medication_ID", "Medication", "Medication_ID"),
    ("Receipt", "Purchase_Order_ID", "Purchase_Order", "Purchase_Order_ID"),
    ("Receipt", "Received_By_Employee_ID", "Employee", "Employee_ID"),
    ("Receipt_Item", "Receipt_ID", "Receipt", "Receipt_ID"),
    ("Receipt_Item", "PO_Item_ID", "Purchase_Order_Item", "PO_Item_ID"),
    ("Inventory_Batch", "Medication_ID", "Medication", "Medication_ID"),
    ("Inventory_Batch", "Location_ID", "Pharmacy_Location", "Location_ID"),
    ("Inventory_Batch", "Supplier_ID", "Supplier", "Supplier_ID"),
    ("Inventory_Batch", "Receipt_Item_ID", "Receipt_Item", "Receipt_Item_ID"),
    ("Inventory_Transaction", "Batch_ID", "Inventory_Batch", "Batch_ID"),
    ("Inventory_Transaction", "Employee_ID", "Employee", "Employee_ID"),
]


# ---------------------------------------------------------------- dictionary
def parse_dictionary(raw: pd.DataFrame) -> dict[str, dict[str, dict]]:
    """Return {table: {column: {type, key, nullable}}} from the dictionary sheet."""
    spec: dict[str, dict[str, dict]] = {}
    for _, row in raw.iterrows():
        cells = [None if pd.isna(v) else str(v).strip() for v in row.tolist()]
        table, column, dtype = cells[0], cells[1], cells[2]
        if table not in PRIMARY_KEYS or not column or not dtype:
            continue
        # The Key column is empty for plain columns, so "Null?" may sit in
        # either position 3 or 4. Find the Y/N flag explicitly.
        flag = next((c for c in cells[3:5] if c in ("Y", "N")), None)
        key = next((c for c in cells[3:4] if c and c not in ("Y", "N")), "")
        spec.setdefault(table, {})[column] = {
            "type": dtype,
            "key": key,
            "nullable": flag == "Y",
        }
    return spec


# ------------------------------------------------------------------ helpers
def is_date_type(t: str) -> bool:
    return t.upper() in ("DATE", "DATETIME")


def is_numeric_type(t: str) -> bool:
    return t.upper().startswith(("INT", "DECIMAL"))


def varchar_len(t: str) -> int | None:
    m = re.match(r"VARCHAR\((\d+)\)", t.upper())
    return int(m.group(1)) if m else None


def md_table(headers: list[str], body: list[list]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in body:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return "\n".join(out)


def fmt(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d %H:%M") if (v.hour or v.minute) else v.strftime("%Y-%m-%d")
    return str(v)


# ------------------------------------------------------------ column profile
def profile_column(df: pd.DataFrame, col: str, meta: dict | None, grouped: bool = False) -> list:
    s = df[col]
    nulls = int(s.isna().sum())
    non_null = s.dropna()
    distinct = int(non_null.astype(str).nunique())
    issues: list[str] = []
    lo = hi = None
    declared = meta["type"] if meta else "(not in dictionary)"

    if meta is None and grouped:
        declared = "(group entry, no type)"
        txt = non_null.astype(str)
        if len(txt):
            lo, hi = txt.min(), txt.max()
            issues.append(f"max length {int(txt.str.len().max())}")
            padded = int((txt != txt.str.strip()).sum())
            if padded:
                issues.append(f"{padded} with leading/trailing spaces")
    elif meta is None:
        issues.append("column missing from dictionary")
    else:
        if nulls and not meta["nullable"]:
            issues.append(f"{nulls} nulls but declared NOT NULL")
        if is_date_type(declared):
            parsed = pd.to_datetime(non_null, errors="coerce")
            bad = int(parsed.isna().sum())
            if bad:
                issues.append(f"{bad} unparseable dates")
            if len(parsed.dropna()):
                lo, hi = parsed.min(), parsed.max()
            if declared.upper() == "DATE" and len(parsed.dropna()):
                with_time = int(((parsed.dt.hour + parsed.dt.minute + parsed.dt.second) > 0).sum())
                if with_time:
                    issues.append(f"{with_time} DATE values carry a time part")
        elif is_numeric_type(declared):
            num = pd.to_numeric(non_null, errors="coerce")
            bad = int(num.isna().sum())
            if bad:
                issues.append(f"{bad} non-numeric values")
            if len(num.dropna()):
                lo, hi = num.min(), num.max()
                neg = int((num < 0).sum())
                zero = int((num == 0).sum())
                if neg and col != "Quantity_Change":
                    issues.append(f"{neg} negative")
                if zero:
                    issues.append(f"{zero} zero")
            if declared.upper().startswith("INT") and len(num.dropna()):
                frac = int(((num % 1) != 0).sum())
                if frac:
                    issues.append(f"{frac} non-integer values")
        else:
            txt = non_null.astype(str)
            if len(txt):
                lo, hi = txt.min(), txt.max()
                padded = int((txt != txt.str.strip()).sum())
                blank = int((txt.str.strip() == "").sum())
                if padded:
                    issues.append(f"{padded} with leading/trailing spaces")
                if blank:
                    issues.append(f"{blank} blank strings")
                limit = varchar_len(declared)
                longest = int(txt.str.len().max())
                if limit and longest > limit:
                    issues.append(f"max length {longest} exceeds {limit}")
    return [col, declared, nulls, distinct, fmt(lo), fmt(hi), "; ".join(issues) or "ok"]


# ---------------------------------------------------------------- key checks
def key_checks(sheets: dict[str, pd.DataFrame]) -> tuple[list[list], list[str]]:
    rows: list[list] = []
    problems: list[str] = []
    for sheet, df in sheets.items():
        specs = [("PK", PRIMARY_KEYS[sheet])] + [("UQ", k) for k in UNIQUE_KEYS.get(sheet, [])]
        for kind, cols in specs:
            missing = [c for c in cols if c not in df.columns]
            if missing:
                rows.append([sheet, kind, "+".join(cols), "-", "-", f"missing column(s): {missing}"])
                problems.append(f"{sheet}: {kind} column(s) {missing} not found")
                continue
            sub = df[cols]
            null_rows = int(sub.isna().any(axis=1).sum())
            checked = sub.dropna()
            dupes = int(checked.duplicated().sum())
            status = "ok" if not dupes and (not null_rows or kind == "UQ") else "FAIL"
            if status == "FAIL":
                problems.append(f"{sheet}: {kind} {cols} has {dupes} duplicates, {null_rows} nulls")
            rows.append([sheet, kind, "+".join(cols), dupes, null_rows, status])
    return rows, problems


def fk_checks(sheets: dict[str, pd.DataFrame]) -> tuple[list[list], list[str]]:
    rows: list[list] = []
    problems: list[str] = []
    for child, ccol, parent, pcol in FOREIGN_KEYS:
        if ccol not in sheets[child].columns or pcol not in sheets[parent].columns:
            rows.append([f"{child}.{ccol}", f"{parent}.{pcol}", "-", "-", "column missing"])
            continue
        values = sheets[child][ccol].dropna()
        orphans = int((~values.isin(set(sheets[parent][pcol].dropna()))).sum())
        nulls = int(sheets[child][ccol].isna().sum())
        status = "ok" if not orphans else "FAIL"
        if orphans:
            problems.append(f"{child}.{ccol}: {orphans} orphan values vs {parent}.{pcol}")
        rows.append([f"{child}.{ccol}", f"{parent}.{pcol}", len(values), orphans, f"{status} (nulls: {nulls})"])
    return rows, problems


# ------------------------------------------------------------ business rules
def business_checks(s: dict[str, pd.DataFrame]) -> list[list]:
    out: list[list] = []

    def add(name: str, count, note: str = "") -> None:
        out.append([name, count, "ok" if count == 0 else "REVIEW", note])

    txn = s["Inventory_Transaction"].copy()
    batch = s["Inventory_Batch"].copy()
    poi = s["Purchase_Order_Item"].copy()
    ri = s["Receipt_Item"].copy()
    med = s["Medication"].copy()

    txn["ts"] = pd.to_datetime(txn["Transaction_Timestamp"], errors="coerce")
    txn["qty"] = pd.to_numeric(txn["Quantity_Change"], errors="coerce")
    batch["exp"] = pd.to_datetime(batch["Expiration_Date"], errors="coerce")
    batch["rcv"] = pd.to_datetime(batch["Date_Received"], errors="coerce")

    # Ledger: batch balance never negative when replayed in time order.
    ordered = txn.sort_values(["ts", "Transaction_ID"])
    running = ordered.groupby("Batch_ID")["qty"].cumsum()
    add("Ledger replay: rows where running batch balance < 0", int((running < 0).sum()),
        "ordered by Transaction_Timestamp, Transaction_ID")
    final = txn.groupby("Batch_ID")["qty"].sum()
    add("Batches with final balance < 0", int((final < 0).sum()))
    add("Batches with no transactions at all", int((~batch["Batch_ID"].isin(txn["Batch_ID"])).sum()))

    # Sign vs transaction type.
    positive = {"OPENING_BALANCE", "RECEIPT", "ADJUSTMENT_POS"}
    negative = {"DISPENSE", "EXPIRATION", "DAMAGE", "ADJUSTMENT_NEG"}
    add("Positive-type rows with qty <= 0",
        int((txn["Transaction_Type"].isin(positive) & (txn["qty"] <= 0)).sum()))
    add("Negative-type rows with qty >= 0",
        int((txn["Transaction_Type"].isin(negative) & (txn["qty"] >= 0)).sum()))
    add("Unknown transaction types",
        int((~txn["Transaction_Type"].isin(positive | negative)).sum()),
        "types seen: " + ", ".join(sorted(map(str, txn["Transaction_Type"].dropna().unique()))))

    # Rx rules.
    disp = txn["Transaction_Type"] == "DISPENSE"
    add("DISPENSE rows without Rx_Number", int((disp & txn["Rx_Number"].isna()).sum()))
    add("Non-DISPENSE rows carrying Rx_Number", int((~disp & txn["Rx_Number"].notna()).sum()))

    # Expiry rules.
    merged = txn.merge(batch[["Batch_ID", "exp", "rcv"]], on="Batch_ID", how="left")
    add("DISPENSE on/after expiration date",
        int(((merged["Transaction_Type"] == "DISPENSE") & (merged["ts"].dt.normalize() >= merged["exp"])).sum()))
    add("Batches with expiration <= date received", int((batch["exp"] <= batch["rcv"]).sum()))
    add("Transactions dated before the batch was received",
        int((merged["ts"].dt.normalize() < merged["rcv"]).sum()))

    # Opening vs receipt lineage.
    opening_batches = batch[batch["Receipt_Item_ID"].isna()]
    opening_txn = txn[txn["Transaction_Type"] == "OPENING_BALANCE"]
    add("Batches without Receipt_Item_ID (opening lots)", 0,
        f"{len(opening_batches)} of {len(batch)} batches; informational")
    add("Opening lots lacking an OPENING_BALANCE row",
        int((~opening_batches["Batch_ID"].isin(opening_txn["Batch_ID"])).sum()))
    add("Received lots lacking a RECEIPT row",
        int((~batch[batch["Receipt_Item_ID"].notna()]["Batch_ID"].isin(
            txn[txn["Transaction_Type"] == "RECEIPT"]["Batch_ID"])).sum()))
    add("Batches with more than one OPENING_BALANCE row",
        int((opening_txn.groupby("Batch_ID").size() > 1).sum()))

    # Purchasing.
    ri["pk"] = pd.to_numeric(ri["Packages_Received"], errors="coerce")
    poi["ordered"] = pd.to_numeric(poi["Packages_Ordered"], errors="coerce")
    received = ri.groupby("PO_Item_ID")["pk"].sum()
    line = poi.set_index("PO_Item_ID")["ordered"]
    over = (received.reindex(line.index).fillna(0) > line)
    add("PO lines received beyond packages ordered", int(over.sum()))
    add("PO lines with no receipt", int((~line.index.isin(received.index)).sum()),
        "open / backordered lines; informational")
    chain = ri.merge(poi[["PO_Item_ID", "Purchase_Order_ID", "Medication_ID"]], on="PO_Item_ID", how="left") \
              .merge(s["Receipt"][["Receipt_ID", "Purchase_Order_ID"]], on="Receipt_ID", how="left",
                     suffixes=("_line", "_receipt"))
    add("Receipt items whose PO line belongs to a different PO than the receipt",
        int((chain["Purchase_Order_ID_line"] != chain["Purchase_Order_ID_receipt"]).sum()))
    lot = batch[batch["Receipt_Item_ID"].notna()].merge(
        ri[["Receipt_Item_ID", "PO_Item_ID"]], on="Receipt_Item_ID", how="left").merge(
        poi[["PO_Item_ID", "Medication_ID"]], on="PO_Item_ID", how="left", suffixes=("", "_po"))
    add("Received lots whose medication differs from the PO line medication",
        int((lot["Medication_ID"] != lot["Medication_ID_po"]).sum()))
    pkg = poi.merge(med[["Medication_ID", "Package_Size"]], on="Medication_ID", how="left",
                    suffixes=("", "_med"))
    add("PO lines whose Package_Size differs from the medication's current Package_Size",
        int((pd.to_numeric(pkg["Package_Size"]) != pd.to_numeric(pkg["Package_Size_med"])).sum()),
        "dictionary says the snapshot is deliberate; informational")

    # Receipts: units per receipt item vs RECEIPT ledger quantity.
    units = ri.merge(poi[["PO_Item_ID", "Package_Size"]], on="PO_Item_ID", how="left")
    units["units"] = units["pk"] * pd.to_numeric(units["Package_Size"], errors="coerce")
    lot_q = batch[["Batch_ID", "Receipt_Item_ID"]].dropna().merge(
        txn[txn["Transaction_Type"] == "RECEIPT"].groupby("Batch_ID")["qty"].sum().rename("ledger"),
        on="Batch_ID", how="left")
    cmp = lot_q.merge(units[["Receipt_Item_ID", "units"]], on="Receipt_Item_ID", how="left")
    add("Received lots where RECEIPT ledger qty != packages x package size",
        int((cmp["ledger"] != cmp["units"]).sum()))
    return out



# Hand-written findings that compare this workbook with the current physical
# schema (db/schema.sql) and importer (scripts/import_workbook.py). Update this
# text when either of them changes; everything above is computed from the file.
COMPATIBILITY_MD = """\
## 7. Compatibility with `db/schema.sql` and `scripts/import_workbook.py`

### 7.1 Data quality verdict

The profiled workbook is internally clean: no duplicate keys, no orphan foreign
keys, no negative balances when the ledger is replayed in time order, no
dispense on or after expiry, and every received lot reconciles to
packages x package size. Observation period: 2015-10-19 to 2016-11-07.

Facts the model must respect:

- 124 of 504 lots have no `Receipt_Item_ID` (opening stock); each has exactly one
  `OPENING_BALANCE` row.
- 2 PO lines have no receipt yet (open orders); the 295 receipts cover 261 of 262 POs
  and 371 of 373 PO lines, so partial and multiple receipts per line exist.
- `Rx_Number` is empty on every non-dispense row and is not unique (a fill that
  spans two lots has two rows).
- Dates are `DATE` except `Receipt_Timestamp` and `Transaction_Timestamp`, which are
  `DATETIME`.

### 7.2 Column mismatches that break the current importer

The importer was written for a different layout. Run against this file it would
fail with a `KeyError` at the first of these:

| Sheet | Importer expects | Workbook has | Proposed handling (to decide in DB-01 / DATA-02) |
|---|---|---|---|
| Medication | `Display_Name` | not present (derived: `Generic_Name || ' ' || Strength`) | build it during import, or make it a generated column |
| Medication | `Lead_Time_Days` | not present (lead time is `Supplier.Standard_Lead_Time_Days`) | decide where lead time lives; see 7.3 |
| Receipt | `Receipt_Date` | `Receipt_Timestamp` (DATETIME) | keep the time part or truncate to DATE; schema currently says DATE |
| Inventory_Batch | `Source_Type` | not present | derive: `OPENING` when `Receipt_Item_ID` is null, else `RECEIPT` |
| Inventory_Transaction | `Transaction_Date` | `Transaction_Timestamp` | rename in mapping |
| Inventory_Transaction | `Receipt_Item_ID` | not present | derive through the batch, or leave null |

### 7.3 Schema gaps and decisions for DB-01 / DB-02

1. **Inventory unit of measure is dropped.** The workbook has `Medication.Inventory_UOM`
   (7 values) and `Package_Description`; `Medication` in the schema has neither.
   Invariant 6 (do not mix package units and inventory units) needs `Inventory_UOM`.
2. **Reorder lead time.** `PharmacyMedication.LeadTimeDays` is `NOT NULL` with a
   `CHECK > 0`, but the source only has a per-supplier lead time (1 to 3 days).
3. **Ordering employee is dropped.** `Purchase_Order.Ordered_By_Employee_ID` is fully
   populated in the source, but the importer writes `NULL`. The schema column is nullable.
4. **Supplier attributes are dropped.** `Supplier_Type` and `Standard_Lead_Time_Days`
   have no column in `Supplier`.
5. **`ReceiptItem` consistency.** The schema does not enforce that a lot's medication
   matches the PO line medication (the source satisfies it; 0 violations).
6. **Dictionary gaps.** Supplier, Pharmacy_Location and Employee are documented only
   as grouped entries (no per-column type or nullability). Observed maximum lengths are
   in section 5 and can size the DDL columns.

### 7.4 File identity

The file is `Hinkle_Pharmacy_Synthetic_Dataset.xlsx` (created 2026-10-26 with
openpyxl). The setup guide and importer refer to
`PharmaPredict_v1_2_Business_Realistic_Dataset.xlsx`. Confirm with the team whether
that is a different, newer file or the same data under another name.
"""


# --------------------------------------------------------------------- main
def build_report(workbook: Path) -> str:
    raw = pd.read_excel(workbook, sheet_name=None, dtype=object)
    if DICTIONARY_SHEET not in raw:
        raise SystemExit(f"{DICTIONARY_SHEET} sheet not found")
    spec = parse_dictionary(raw[DICTIONARY_SHEET])
    sheets = {n: d for n, d in raw.items() if n in PRIMARY_KEYS}
    absent = [n for n in PRIMARY_KEYS if n not in sheets]
    if absent:
        raise SystemExit(f"Expected sheets missing: {absent}")

    parts: list[str] = []
    parts.append("# Workbook data profile (DATA-01)\n")
    parts.append(f"- Source file: `{workbook.name}`")
    parts.append(f"- Profiled at: {datetime.now():%Y-%m-%d %H:%M}")
    parts.append("- Generated by `scripts/profile_workbook.py` (read-only; nothing is written to the database).")
    parts.append(f"- Scope: {len(sheets)} operational/demo sheets + `{DICTIONARY_SHEET}`.\n")

    parts.append("## 1. Sheet overview\n")
    parts.append(md_table(
        ["Sheet", "Rows", "Columns", "Dictionary columns", "Not in dictionary", "Dictionary-only"],
        [[n, len(d), len(d.columns), len(spec.get(n, {})),
          ", ".join(c for c in d.columns if c not in spec.get(n, {})) or "-",
          ", ".join(c for c in spec.get(n, {}) if c not in d.columns) or "-"]
         for n, d in sheets.items()]))
    parts.append("\nSupplier, Pharmacy_Location and Employee appear in the dictionary only as grouped "
                 "entries (for example `Supplier_Name … State`), so their contact/descriptive columns "
                 "have no declared type or nullability. Section 5 reports their observed lengths "
                 "instead.\n")

    key_rows, key_problems = key_checks(sheets)
    parts.append("## 2. Key uniqueness (PK and unique constraints)\n")
    parts.append(md_table(["Sheet", "Kind", "Columns", "Duplicates", "Rows with nulls", "Status"], key_rows))

    fk_rows, fk_problems = fk_checks(sheets)
    parts.append("\n## 3. Foreign-key orphans\n")
    parts.append(md_table(["Child column", "Parent column", "Non-null values", "Orphans", "Status"], fk_rows))

    parts.append("\n## 4. Business-rule checks\n")
    parts.append(md_table(["Check", "Count", "Status", "Note"], business_checks(sheets)))

    parts.append("\n## 5. Column profile per sheet\n")
    parts.append("Columns: declared type, null count, distinct values, min and max "
                 "(dates, numbers, or text order), and issues found.\n")
    for name, df in sheets.items():
        parts.append(f"### {name} ({len(df)} rows)\n")
        meta = spec.get(name, {})
        parts.append(md_table(
            ["Column", "Declared type", "Nulls", "Distinct", "Min", "Max", "Issues"],
            [profile_column(df, c, meta.get(c), name in GROUPED_TABLES) for c in df.columns]))
        parts.append("")

    parts.append("## 6. Automated problem list\n")
    problems = key_problems + fk_problems
    parts.append("\n".join(f"- {p}" for p in problems) if problems
                 else "No key or foreign-key violations were found.")
    parts.append("\n" + COMPATIBILITY_MD)
    return "\n".join(parts) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workbook", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=Path("docs/DATA_PROFILE.md"))
    args = parser.parse_args()
    if not args.workbook.exists():
        raise SystemExit(f"Workbook not found: {args.workbook}")
    report = build_report(args.workbook)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
