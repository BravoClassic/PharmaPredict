"""Issues found by the validator and how they are shown."""
from __future__ import annotations

import csv
import hashlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

REJECT, WARNING = "reject", "warning"


def sha256_of(path: Path) -> str:
    """The fingerprint of a file, so a report says exactly which workbook it describes."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()

# Rule id -> (level, what it checks). Mirrors docs/ETL_SPEC.md, section 5.
RULES = {
    "V-01": (REJECT, "The file opens, all 11 sheets exist and every expected column is present"),
    "V-02": (WARNING, "A sheet has extra columns (ignored)"),
    "V-03": (REJECT, "A sheet has no rows (Scenario_Metadata may be empty)"),
    "V-10": (REJECT, "A required column is empty"),
    "V-11": (REJECT, "A text value is longer than its target column"),
    "V-12": (REJECT, "A value cannot be converted (integer, money, date or date-time)"),
    "V-13": (REJECT, "A number is outside its allowed range"),
    "V-14": (REJECT, "A code is outside its list (unit, transaction type, state)"),
    "V-20": (REJECT, "A primary key is empty or repeated within its sheet"),
    "V-21": (REJECT, "A unique rule is broken (NDC, lot, receipt item, line, medication, manufacturer name)"),
    "V-22": (REJECT, "A reference points to a row that does not exist"),
    "V-23": (REJECT, "Pharmacy_Location does not have exactly one row"),
    "V-30": (REJECT, "Expected_Date is before Order_Date"),
    "V-31": (REJECT, "Expiration_Date is not after Date_Received"),
    "V-32": (REJECT, "A received item belongs to a PO line of another order than its receipt"),
    "V-33": (REJECT, "A received lot differs from its purchase chain (medication, supplier, date, cost)"),
    "V-34": (REJECT, "A received lot's RECEIPT movement is missing, repeated or has the wrong quantity"),
    "V-35": (REJECT, "More packages received than ordered for a PO line"),
    "V-36": (REJECT, "Opening lots need exactly one OPENING_BALANCE movement; received lots none"),
    "V-40": (REJECT, "The sign of a movement does not follow its type"),
    "V-41": (REJECT, "A DISPENSE has no Rx_Number, or another type has one"),
    "V-42": (REJECT, "A DISPENSE is dated on or after the expiration of its lot"),
    "V-43": (REJECT, "A movement is dated before its lot was received"),
    "V-44": (REJECT, "A lot balance goes negative when its movements are replayed in order"),
    "W-02": (WARNING, "A cost needed rounding to 4 decimals"),
    "W-03": (WARNING, "A PO line has no receipt (open order)"),
    "W-04": (WARNING, "A lot is expired at the reference time and still has stock"),
}


@dataclass
class Issue:
    rule: str
    level: str
    sheet: str
    row: Optional[int]  # Excel row number (the header is row 1); None for sheet-level issues
    column: str
    value: str
    message: str


class Report:
    def __init__(self) -> None:
        self.issues: list[Issue] = []
        self.rows: dict[str, int] = {}

    def add(self, rule: str, sheet: str, row: Optional[int], column: str, value, message: str) -> None:
        text = "" if value is None else str(value)
        if len(text) > 60:
            text = text[:57] + "..."
        self.issues.append(Issue(rule, RULES[rule][0], sheet, row, column, text, message))

    def count(self, rule: str) -> int:
        return sum(1 for i in self.issues if i.rule == rule)

    @property
    def rejects(self) -> list[Issue]:
        return [i for i in self.issues if i.level == REJECT]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.level == WARNING]

    @property
    def accepted(self) -> bool:
        return not self.rejects

    def write_csv(self, path: Path) -> None:
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["rule", "level", "sheet", "excel_row", "column", "value", "message"])
            for i in self.issues:
                writer.writerow([i.rule, i.level, i.sheet, i.row or "", i.column, i.value, i.message])

    def summary_lines(self, per_rule: int = 50) -> list[str]:
        counts = Counter(i.rule for i in self.issues)
        lines = ["Rules checked:", f"  {'rule':5} {'level':8} {'issues':>7}  description"]
        for rule, (level, text) in RULES.items():
            lines.append(f"  {rule:5} {level:8} {counts.get(rule, 0):>7}  {text}")
        shown = Counter()
        detail = []
        for i in self.issues:
            if shown[i.rule] >= per_rule:
                continue
            shown[i.rule] += 1
            where = f"{i.sheet} row {i.row}" if i.row else i.sheet
            detail.append(f"  {i.rule} {i.level:7} {where}, column {i.column or '-'}: {i.message}"
                          + (f" (value: {i.value})" if i.value else ""))
        if detail:
            lines += ["", f"Issues (first {per_rule} of each rule):"] + detail
        return lines
