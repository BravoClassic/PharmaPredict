"""Compare the database with the workbook after a load (docs/ETL_SPEC.md, section 8).

Everything expected is computed from the workbook itself, so the checks work for any workbook,
not only for the one used while writing them. The comparison runs inside the load transaction:
if anything does not match, the load is rolled back.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.engine import Connection

from .mapping import LOAD_ORDER

OK, FAIL, SKIPPED = "ok", "FAIL", "skipped"


@dataclass
class TableRow:
    table: str
    in_workbook: int
    inserted: int
    unchanged: int
    extra_in_database: int
    in_database: int

    @property
    def status(self) -> str:
        complete = self.inserted + self.unchanged == self.in_workbook
        counted = self.in_database == self.in_workbook + self.extra_in_database
        return OK if complete and counted else FAIL


@dataclass
class ForeignKeyRow:
    name: str
    table: str
    columns: tuple
    ref_table: str
    ref_columns: tuple
    orphans: int

    @property
    def status(self) -> str:
        return OK if self.orphans == 0 else FAIL


@dataclass
class LedgerRow:
    code: str
    workbook_rows: int
    database_rows: int
    workbook_sum: int
    database_sum: int

    @property
    def status(self) -> str:
        return OK if (self.workbook_rows, self.workbook_sum) == (self.database_rows, self.database_sum) else FAIL


@dataclass
class Check:
    name: str
    expected: str
    actual: str
    status: str
    note: str = ""


@dataclass
class Reconciliation:
    tables: list = field(default_factory=list)
    foreign_keys: list = field(default_factory=list)
    ledger: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    skipped_reason: str = ""

    @property
    def failures(self) -> list[str]:
        out = [f"rows in {r.table}" for r in self.tables if r.status == FAIL]
        out += [f"foreign key {r.name}: {r.orphans} orphan(s)" for r in self.foreign_keys if r.status == FAIL]
        out += [f"ledger type {r.code}" for r in self.ledger if r.status == FAIL]
        out += [c.name for c in self.checks if c.status == FAIL]
        return out

    @property
    def ok(self) -> bool:
        return not self.failures


def _fmt(value) -> str:
    return f"{value:,}" if isinstance(value, int) else str(value)


def _foreign_keys(conn: Connection) -> list[ForeignKeyRow]:
    rows = conn.execute(text(
        "SELECT constraint_name AS name, table_name AS t, column_name AS c, "
        "referenced_table_name AS rt, referenced_column_name AS rc "
        "FROM information_schema.key_column_usage "
        "WHERE table_schema = DATABASE() AND referenced_table_name IS NOT NULL "
        "ORDER BY constraint_name, ordinal_position")).mappings().all()
    grouped = defaultdict(list)
    for r in rows:
        grouped[r["name"]].append(r)
    result = []
    for name, parts in sorted(grouped.items()):
        child, parent = parts[0]["t"], parts[0]["rt"]
        join = " AND ".join(f"c.{p['c']} = p.{p['rc']}" for p in parts)
        present = " AND ".join(f"c.{p['c']} IS NOT NULL" for p in parts)
        orphans = conn.scalar(text(
            f"SELECT COUNT(*) FROM {child} c LEFT JOIN {parent} p ON {join} "
            f"WHERE p.{parts[0]['rc']} IS NULL AND {present}"))
        result.append(ForeignKeyRow(name, child, tuple(p["c"] for p in parts), parent,
                                    tuple(p["rc"] for p in parts), orphans))
    return result


def reconcile(conn: Connection, converted: dict, plan) -> Reconciliation:
    """Check the database against the workbook sheets in ``converted``."""
    rec = Reconciliation()

    # 1. rows per table
    for name in LOAD_ORDER:
        p = plan.tables[name]
        rec.tables.append(TableRow(name, p.in_workbook, p.inserted, p.unchanged, p.extra_in_database,
                                   conn.scalar(text(f"SELECT COUNT(*) FROM {name}"))))

    # 2. orphans of every foreign key
    rec.foreign_keys = _foreign_keys(conn)

    # 3. to 6. need the ledger and the lots to be exactly the workbook's
    extra = {n: plan.tables[n].extra_in_database for n in ("InventoryBatch", "InventoryTransaction")}
    if any(extra.values()):
        rec.skipped_reason = ("the database has rows that are not in the workbook "
                              f"({', '.join(f'{n}: {v:,}' for n, v in extra.items() if v)}), "
                              "so ledger, balance and value totals cannot be compared with it")
        return rec

    ledger = converted["Inventory_Transaction"].to_dict("records")
    lots = converted["Inventory_Batch"].to_dict("records")

    # 3. ledger rows and quantity per type
    workbook = defaultdict(lambda: [0, 0])
    balance = defaultdict(int)
    for row in ledger:
        workbook[row["Transaction_Type"]][0] += 1
        workbook[row["Transaction_Type"]][1] += row["Quantity_Change"]
        balance[row["Batch_ID"]] += row["Quantity_Change"]
    database = {code: (n, int(s)) for code, n, s in conn.execute(text(
        "SELECT TransactionType, COUNT(*), SUM(QuantityChange) FROM InventoryTransaction GROUP BY TransactionType"))}
    for code in sorted(set(workbook) | set(database)):
        w, d = workbook.get(code, [0, 0]), database.get(code, (0, 0))
        rec.ledger.append(LedgerRow(code, w[0], d[0], w[1], d[1]))

    # 4. balance of every lot, from the view the application uses
    view = {b: int(q) for b, q in conn.execute(text("SELECT BatchID, QuantityOnHand FROM vw_batch_balance"))}
    wanted = {lot["Batch_ID"]: balance.get(lot["Batch_ID"], 0) for lot in lots}
    different = sorted(b for b in wanted if view.get(b) != wanted[b])
    negative = sorted(b for b, q in view.items() if q < 0)
    rec.checks.append(Check(
        "Balance of every lot (vw_batch_balance) equals the workbook ledger sum",
        f"{len(wanted):,} lots equal", f"{len(wanted) - len(different):,} equal, {len(different)} different",
        OK if not different and len(view) == len(wanted) else FAIL,
        ", ".join(different[:5])))
    rec.checks.append(Check("No lot has a negative balance", "0", str(len(negative)),
                            OK if not negative else FAIL, ", ".join(negative[:5])))

    # 5. value of the stock
    wanted_value = sum((Decimal(wanted[lot["Batch_ID"]]) * lot["Unit_Cost"] for lot in lots), Decimal(0))
    database_value = conn.scalar(text("SELECT COALESCE(SUM(InventoryValue), 0) FROM vw_batch_balance"))
    rec.checks.append(Check("Total inventory value equals the workbook (balance x unit cost)",
                            f"{wanted_value:,.4f}", f"{Decimal(database_value):,.4f}",
                            OK if Decimal(database_value) == wanted_value else FAIL))

    # 6. lots by origin
    opening = sum(1 for lot in lots if lot["Receipt_Item_ID"] is None)
    origin = dict(conn.execute(text("SELECT SourceType, COUNT(*) FROM InventoryBatch GROUP BY SourceType")).all())
    got = (origin.get("OPENING", 0), origin.get("RECEIPT", 0))
    rec.checks.append(Check("Lots by origin (SourceType): opening / received",
                            f"{opening:,} / {len(lots) - opening:,}", f"{got[0]:,} / {got[1]:,}",
                            OK if got == (opening, len(lots) - opening) else FAIL))

    # 7. the reference clock
    last = max(row["Transaction_Timestamp"] for row in ledger)
    clock = conn.scalar(text("SELECT AsOfTimestamp FROM vw_reference_clock"))
    rec.checks.append(Check("Reference clock equals the latest transaction time", str(last), str(clock),
                            OK if clock == last else FAIL))
    return rec


# ----------------------------------------------------------------------------- report
def summary_lines(rec: Reconciliation) -> list[str]:
    lines = ["Reconciliation (database against workbook):",
             f"  {'table':22} {'workbook':>9} {'in db':>9} {'status':>7}"]
    for r in rec.tables:
        lines.append(f"  {r.table:22} {r.in_workbook:>9,} {r.in_database:>9,} {r.status:>7}")
    bad = [r for r in rec.foreign_keys if r.status == FAIL]
    lines.append(f"  foreign keys: {len(rec.foreign_keys)} checked, {len(bad)} with orphans")
    for r in rec.ledger:
        lines.append(f"  ledger {r.code:16} rows {r.workbook_rows:>7,} / {r.database_rows:>7,}   "
                     f"quantity {r.workbook_sum:>10,} / {r.database_sum:>10,}   {r.status}")
    for c in rec.checks:
        lines.append(f"  {c.status:7} {c.name}: expected {c.expected}, found {c.actual}")
    if rec.skipped_reason:
        lines.append(f"  skipped: {rec.skipped_reason}")
    return lines


def render_markdown(rec: Reconciliation, meta: dict) -> str:
    """The reconciliation report as a Markdown document."""
    out = ["# Import and reconciliation report (DATA-03)", ""]
    out += [
        f"- **Result:** {'RECONCILED. The database matches the workbook.' if rec.ok else 'FAILED: ' + '; '.join(rec.failures)}",
        f"- **Workbook:** `{meta['workbook']}`",
        f"- **SHA-256:** `{meta['sha256']}`",
        f"- **Database:** MySQL {meta['server_version']}, schema `{meta['database']}`",
        f"- **Run at:** {meta.get('run_at') or datetime.now():%Y-%m-%d %H:%M}",
        f"- **Validation:** accepted, {len(meta['warnings'])} warning(s)",
        "", "Produced by `scripts/import_workbook.py` as defined in `docs/ETL_SPEC.md`. Every expected value is "
        "computed from the workbook; nothing is typed in by hand. The comparison ran inside the load "
        "transaction, so data that did not match would have been rolled back.", "",
        "## 1. Rows per table", "",
        "| Table | In workbook | Inserted | Unchanged | Extra in database | In database | Status |",
        "|---|---|---|---|---|---|---|",
    ]
    out += [f"| `{r.table}` | {r.in_workbook:,} | {r.inserted:,} | {r.unchanged:,} | {r.extra_in_database:,} | {r.in_database:,} | {r.status} |"
            for r in rec.tables]
    total = lambda attr: sum(getattr(r, attr) for r in rec.tables)
    out += [f"| **Total** | {total('in_workbook'):,} | {total('inserted'):,} | {total('unchanged'):,} | {total('extra_in_database'):,} | {total('in_database'):,} | |",
            "", "`TransactionType` (7 codes) comes from the migration and is not part of this count.", "",
            f"## 2. Foreign keys ({len(rec.foreign_keys)})", "",
            "Rows whose reference points to nothing. Every count must be 0.", "",
            "| Constraint | Child columns | Parent | Orphans | Status |", "|---|---|---|---|---|"]
    out += [f"| `{r.name}` | `{r.table}` ({', '.join(r.columns)}) | `{r.ref_table}` ({', '.join(r.ref_columns)}) | {r.orphans:,} | {r.status} |"
            for r in rec.foreign_keys]

    out += ["", "## 3. Ledger by movement type", ""]
    if rec.skipped_reason:
        out += [f"Skipped: {rec.skipped_reason}."]
    else:
        out += ["| Type | Rows (workbook) | Rows (database) | Quantity (workbook) | Quantity (database) | Status |",
                "|---|---|---|---|---|---|"]
        out += [f"| `{r.code}` | {r.workbook_rows:,} | {r.database_rows:,} | {r.workbook_sum:,} | {r.database_sum:,} | {r.status} |"
                for r in rec.ledger]
        out += ["", "## 4. Balances, value and lots", "",
                "| Check | Expected (workbook) | Found (database) | Status |", "|---|---|---|---|"]
        out += [f"| {c.name} | {c.expected} | {c.actual} | {c.status} |" for c in rec.checks]

    out += ["", "## 5. Warnings from the validation", ""]
    if meta["warnings"]:
        out += ["| Rule | Where | Detail |", "|---|---|---|"]
        out += [f"| {w.rule} | {w.sheet} row {w.row}, `{w.column}` | {w.message} ({w.value}) |" for w in meta["warnings"]]
        out += ["", "Warnings do not stop a load. They are listed so they stay visible."]
    else:
        out += ["None."]
    return "\n".join(out) + "\n"
