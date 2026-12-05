"""Check the workbook against the rules of docs/ETL_SPEC.md. Read-only: no database is used.

Usage:
    python scripts/validate_workbook.py --workbook data/Hinkle_Pharmacy_Synthetic_Dataset.xlsx
    python scripts/validate_workbook.py --workbook FILE --issues-csv issues.csv

Exit code 0 when the workbook can be loaded (warnings are allowed), 1 when any rule of level
"reject" fails.
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

from workbook_etl.report import RULES
from workbook_etl.validate import validate_workbook


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workbook", required=True, type=Path)
    parser.add_argument("--issues-csv", type=Path, help="write every issue to this CSV file")
    parser.add_argument("--per-rule", type=int, default=50, help="issues shown per rule (default 50)")
    args = parser.parse_args()

    print(f"File: {args.workbook}")
    if args.workbook.exists():
        print(f"SHA-256: {sha256_of(args.workbook)}")

    report = validate_workbook(args.workbook)
    if report.rows:
        print("Rows per sheet: " + ", ".join(f"{name} {n:,}" for name, n in report.rows.items()))
    print()
    print("\n".join(report.summary_lines(args.per_rule)))

    if args.issues_csv:
        report.write_csv(args.issues_csv)
        print(f"\nAll issues written to {args.issues_csv}")

    print()
    if report.accepted:
        print(f"RESULT: ACCEPTED. 0 rejects, {len(report.warnings)} warning(s). The workbook can be loaded.")
        return 0
    rules = sorted({i.rule for i in report.rejects})
    print(f"RESULT: REJECTED. {len(report.rejects)} reject issue(s) in rule(s) {', '.join(rules)}. Nothing would be loaded.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
