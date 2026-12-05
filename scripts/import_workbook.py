"""Load the PharmaPredict synthetic workbook into MySQL.

Usage:
    python scripts/import_workbook.py --workbook data/Hinkle_Pharmacy_Synthetic_Dataset.xlsx
    python scripts/import_workbook.py --workbook FILE --dry-run          # check and plan, write nothing
    python scripts/import_workbook.py --workbook FILE --report out.md    # also write the reconciliation report

What it does (see docs/ETL_SPEC.md):
  1. Checks the whole workbook against the rules. If any reject-level rule fails, nothing is loaded.
  2. Compares the workbook with what the database already holds.
  3. Inserts the missing rows in one transaction, parents first. It never deletes or updates:
     running it twice changes nothing, and a row that exists with different values stops the load.
  4. Before committing, compares the database with the workbook (row counts, foreign keys, ledger
     totals, the balance of every lot, stock value). If anything differs, the load is rolled back.

The connection comes from DATABASE_URL, or from the MYSQL_* settings of .env (see .env.example).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so "app" can be imported
from app.db import make_engine  # noqa: E402

from workbook_etl.load import LoadFailed, ReconciliationFailed, build_rows, load  # noqa: E402
from workbook_etl.mapping import LOAD_ORDER  # noqa: E402
from workbook_etl.reconcile import reconcile, render_markdown, summary_lines  # noqa: E402
from workbook_etl.report import sha256_of  # noqa: E402
from workbook_etl.validate import load_validated  # noqa: E402

SAMPLE_CONFLICTS = 5


def print_plan(result, dry_run: bool) -> None:
    print(f"{'Plan' if dry_run or not result.applied else 'Load'} per table:")
    print(f"  {'table':22} {'in workbook':>11} {'inserted' if result.applied else 'new':>9} {'unchanged':>10} {'extra in db':>12}")
    for name in LOAD_ORDER:
        p = result.plan.tables[name]
        shown = p.inserted if result.applied else len(p.new)
        print(f"  {name:22} {p.in_workbook:>11,} {shown:>9,} {p.unchanged:>10,} {p.extra_in_database:>12,}")


def write_report(path: Path, verification, engine, workbook: Path, warnings) -> None:
    with engine.connect() as conn:
        version, database = conn.execute(text("SELECT VERSION(), DATABASE()")).one()
    meta = {"workbook": workbook.name, "sha256": sha256_of(workbook), "server_version": version,
            "database": database, "warnings": warnings}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_markdown(verification, meta), encoding="utf-8")
    print(f"Report written to {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workbook", required=True, type=Path)
    parser.add_argument("--dry-run", action="store_true", help="check and plan, but write nothing")
    parser.add_argument("--report", type=Path, help="write the reconciliation report (Markdown) to this file")
    parser.add_argument("--skip-reconcile", action="store_true", help="do not compare the database with the workbook")
    parser.add_argument("--issues-csv", type=Path, help="when the workbook is rejected, write every issue here")
    args = parser.parse_args()
    if args.report and (args.dry_run or args.skip_reconcile):
        parser.error("--report needs a real run with the reconciliation enabled")

    print(f"Workbook: {args.workbook}")
    report, converted = load_validated(args.workbook)
    if not report.accepted:
        print("\n".join(report.summary_lines(per_rule=10)))
        if args.issues_csv:
            report.write_csv(args.issues_csv)
            print(f"\nAll issues written to {args.issues_csv}")
        print(f"\nRESULT: REJECTED. {len(report.rejects)} reject issue(s). Nothing was loaded.")
        return 1
    print(f"Validation: accepted ({len(report.warnings)} warning(s)).")

    rows = build_rows(converted)
    engine = make_engine()
    verify = None if args.skip_reconcile else (lambda conn, plan: reconcile(conn, converted, plan))
    try:
        result = load(engine, rows, dry_run=args.dry_run, verify=verify)
    except ReconciliationFailed as exc:
        print("\n".join(summary_lines(exc.verification)))
        print(f"\nRESULT: FAILED. The data did not match the workbook after loading, so it was rolled back.\n  {exc}")
        return 1
    except LoadFailed as exc:
        print(f"\nRESULT: FAILED. The database refused the load and everything was rolled back.\n  {exc}")
        return 1

    print()
    print_plan(result, args.dry_run)

    conflicts = result.plan.conflicts
    if conflicts:
        print(f"\nRESULT: CONFLICT. {len(conflicts)} row(s) already exist with different values. Nothing was loaded.")
        for c in conflicts[:SAMPLE_CONFLICTS]:
            diffs = "; ".join(f"{col}: workbook {w!r}, database {d!r}" for col, w, d in c.differences)
            print(f"  {c.table} {c.key}: {diffs}")
        if len(conflicts) > SAMPLE_CONFLICTS:
            print(f"  ... and {len(conflicts) - SAMPLE_CONFLICTS} more")
        return 1

    if result.verification is not None:
        print()
        print("\n".join(summary_lines(result.verification)))
        if args.report:
            write_report(args.report, result.verification, engine, args.workbook, report.warnings)

    new_rows = sum(len(p.new) for p in result.plan.tables.values())
    if args.dry_run:
        print(f"\nRESULT: DRY RUN. {new_rows:,} row(s) would be inserted. Nothing was written.")
    elif new_rows:
        print(f"\nRESULT: LOADED. {new_rows:,} row(s) inserted and reconciled with the workbook.")
    else:
        print("\nRESULT: NOTHING TO DO. The database already holds every row of the workbook.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
