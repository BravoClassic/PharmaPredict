"""Generate the data dictionary (docs/DATA_DICTIONARY.md) from the live database.

Usage:
    python scripts/generate_data_dictionary.py            # write docs/DATA_DICTIONARY.md
    python scripts/generate_data_dictionary.py --check    # fail if the file is out of date

Everything about tables and columns (types, nullability, keys, constraints and the
descriptions) is read from MySQL's ``information_schema``. The descriptions of columns and
tables come from the COMMENT clauses in ``db/schema.sql``. Only the constraints, views and
the trigger need a sentence written here, because MySQL has no comment for them; the script
stops with an error if one of them has no description, so nothing new can go undocumented.

The connection comes from ``.env`` (see ``.env.example``). The text of CHECK expressions is
formatted by the MySQL server, so ``--check`` is only reliable against the same server
version that produced the file.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db import make_engine  # noqa: E402

OUTPUT = Path("docs/DATA_DICTIONARY.md")

# Tables created by tooling (Alembic's version table) are not part of the model.
SKIP = "table_name NOT IN ('alembic_version')"

CHECK_DESCRIPTIONS = {
    "ck_medication_package_size": "A package holds at least one inventory unit.",
    "ck_medication_uom": "The inventory unit is one of TABLET, CAPSULE, PEN, TUBE, INHALER, NEBULE, BOTTLE (case-sensitive).",
    "ck_pm_target_days": "Target days on hand is greater than zero.",
    "ck_supplier_lead_days": "A supplier lead time is at least one day.",
    "ck_po_expected_date": "The expected delivery date is not before the order date.",
    "ck_poi_line_number": "Line numbers start at 1.",
    "ck_poi_packages": "An order line orders at least one package.",
    "ck_poi_package_size": "The package size snapshot is greater than zero.",
    "ck_poi_unit_cost": "The unit cost is not negative.",
    "ck_ri_packages": "A received line receives at least one package.",
    "ck_batch_expiry": "A lot expires after the date it was received.",
    "ck_batch_cost": "The lot cost is not negative.",
    "ck_inventory_txn_nonzero": "A ledger movement always changes the balance (never zero).",
}

VIEW_DESCRIPTIONS = {
    "vw_batch_balance": "Quantity on hand and value per lot: the signed sum of its ledger movements.",
    "vw_inventory_summary": "Totals per pharmacy and medication, with the reorder policy. QuantityOnHand is split into UsableQuantity (lots not expired at the reference time) and ExpiredQuantity; EarliestActiveExpiration only looks at usable lots.",
    "vw_reference_clock": "The reference time for the historical fixture: the latest ledger timestamp (current time when the ledger is empty).",
    "vw_fefo_eligible": "Lots with a positive balance that have not expired at the reference time. Candidates for first-expired-first-out dispensing.",
    "vw_fefo_queue": "The FEFO queue: eligible lots per pharmacy and medication, with FefoRank (expiration date, then received date, then lot id), the units ahead of each lot, the running total and the days to expiry. Expired and empty lots are not in it.",
    "vw_expiring_60d": "Eligible lots that expire within 60 days of the reference time.",
    "vw_po_status": "Per purchase order: lines, packages ordered, received and outstanding, and the status (OPEN when nothing was received, PARTIAL while packages are outstanding, RECEIVED when all arrived).",
    "vw_units_on_order": "Valid on-order inventory units per pharmacy and medication: outstanding packages times package size, on lines whose expected date is not more than 30 days before the reference time (older lines are stale back-orders and are ignored). Also the number of lines and the earliest expected date.",
    "vw_low_stock": "Inventory summary rows whose usable stock plus valid on-order units is at or below the reorder point. Expired units do not count.",
    "vw_po_line_status": "Per order line: packages ordered, received and outstanding, and the line status (OPEN, PARTIAL or RECEIVED).",
    "vw_transaction_detail": "Each ledger movement with its lot number, medication, pharmacy, the unit cost of its lot and the value of the movement (quantity change times unit cost).",
    "vw_receipt_item_units": "Each received item with the medication, the package size of its order line and the inventory units received (packages times package size).",
    "vw_usage_30d": "Units and cost dispensed per pharmacy and medication in the 30 days that end at the reference time. Only DISPENSE movements count as usage.",
    "vw_reorder_suggestion": "Per pharmacy and medication: usable stock, valid on-order units, average daily usage over 30 days, whether a reorder is needed (usable plus on order at or below the reorder point), whether the usable stock alone is below the reorder point (BelowReorderPoint) and the suggested packages and units to reach the target days on hand, rounded up to whole packages. A suggestion only: placing an order needs human approval.",
    "vw_inventory_turnover": "Per pharmacy and medication: inventory value, units and cost dispensed in 30 days, days of supply (usable units over average daily usage) and annualized turnover (30-day cost of dispensed units, annualized, over the current inventory value). Empty when there was no usage or no value.",
}

ROUTINE_DESCRIPTIONS = {
    "sp_dispense_fefo": (
        "Dispenses a quantity by first-expired-first-out and posts one DISPENSE movement per lot taken. It "
        "locks the candidate lots in FEFO order, refuses the whole request before writing anything when the "
        "usable stock is not enough, and returns the movements it posted. Call it inside a transaction."
    ),
    "sp_check_receipt_line": (
        "Refuses a received line that would take a purchase order line past the packages ordered. It locks "
        "the order line first, so simultaneous receipts are checked one after the other."
    ),
    "sp_check_batch_lineage": (
        "Refuses a received lot whose medication, supplier, unit cost or received date differs from its "
        "purchase order line, order or receipt. Opening lots are not checked."
    ),
}

TRIGGER_DESCRIPTIONS = {
    "trg_inventory_transaction_validate": (
        "Before each ledger insert: the sign of QuantityChange must match the type direction; "
        "a dispense cannot happen on or after the lot expiration date and needs an RxNumber; "
        "and no movement may take the lot balance below zero. The trigger locks the lot first, so "
        "movements posted at the same time are checked one after the other. A RECEIPT movement needs a lot "
        "created by a receipt, equals packages received x package size, and is unique per lot; an "
        "OPENING_BALANCE movement is only for opening lots, one each."
    ),
    "trg_receipt_item_check_ins": (
        "Before a received line is inserted: it cannot take the order line past the packages ordered "
        "(calls sp_check_receipt_line)."
    ),
    "trg_receipt_item_check_upd": (
        "Before a received line is updated: the quantity and order line are fixed once the line has created "
        "a lot; otherwise the same check as on insert."
    ),
    "trg_inventory_batch_lineage_ins": (
        "Before a lot is inserted: a received lot must match its purchase chain (calls sp_check_batch_lineage)."
    ),
    "trg_inventory_batch_lineage_upd": (
        "Before a lot is updated: the same purchase-chain check as on insert."
    ),
    "trg_inventory_transaction_no_update": (
        "Before any update of a ledger row: always refused. The ledger is append-only; a mistake is "
        "corrected by posting an adjustment."
    ),
    "trg_inventory_transaction_no_delete": (
        "Before any delete of a ledger row: always refused. Also stops REPLACE, which deletes the old row."
    ),
}


def esc(value) -> str:
    return "" if value is None else str(value).replace("|", "\\|").replace("\n", " ")


def clean_expression(expr: str) -> str:
    """Make a MySQL expression readable: no backticks, charset prefixes or escaped quotes."""
    expr = expr.replace("\\'", "'").replace("`", "")
    expr = re.sub(r"_utf8mb4|_latin1", "", expr)
    return expr.strip()


def md_table(headers: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(esc(c) for c in row) + " |" for row in rows]
    return "\n".join(out)


def rows_of(conn, sql: str) -> list[dict]:
    return [dict(r) for r in conn.execute(text(sql)).mappings()]


def load_metadata(conn) -> dict:
    schema = "table_schema = DATABASE()"
    meta = {}
    meta["tables"] = rows_of(conn, f"""
        SELECT table_name AS name, table_comment AS comment FROM information_schema.tables
        WHERE {schema} AND table_type = 'BASE TABLE' AND {SKIP} ORDER BY table_name""")
    meta["columns"] = rows_of(conn, f"""
        SELECT c.table_name AS t, c.column_name AS name, c.column_type AS typ,
               c.is_nullable AS nullable, c.column_default AS dflt, c.extra AS extra,
               c.generation_expression AS gen, c.column_comment AS comment
        FROM information_schema.columns c
        WHERE c.{schema} AND c.{SKIP} ORDER BY c.table_name, c.ordinal_position""")
    meta["constraints"] = rows_of(conn, f"""
        SELECT constraint_name AS name, table_name AS t, constraint_type AS kind
        FROM information_schema.table_constraints WHERE constraint_schema = DATABASE() AND {SKIP}""")
    meta["key_usage"] = rows_of(conn, f"""
        SELECT constraint_name AS name, table_name AS t, column_name AS c,
               referenced_table_name AS rt, referenced_column_name AS rc
        FROM information_schema.key_column_usage WHERE {schema} AND {SKIP}
        ORDER BY table_name, constraint_name, ordinal_position""")
    meta["fk_rules"] = rows_of(conn, f"""
        SELECT constraint_name AS name, update_rule AS on_update, delete_rule AS on_delete
        FROM information_schema.referential_constraints WHERE constraint_schema = DATABASE() AND {SKIP}""")
    meta["checks"] = rows_of(conn, f"""
        SELECT cc.constraint_name AS name, tc.table_name AS t, cc.check_clause AS clause
        FROM information_schema.check_constraints cc
        JOIN information_schema.table_constraints tc
          ON tc.constraint_schema = cc.constraint_schema AND tc.constraint_name = cc.constraint_name
        WHERE cc.constraint_schema = DATABASE() ORDER BY tc.table_name, cc.constraint_name""")
    meta["indexes"] = rows_of(conn, f"""
        SELECT table_name AS t, index_name AS name, non_unique AS non_unique, column_name AS c
        FROM information_schema.statistics WHERE {schema} AND {SKIP}
        ORDER BY table_name, index_name, seq_in_index""")
    meta["views"] = rows_of(conn, f"SELECT table_name AS name FROM information_schema.views WHERE {schema} ORDER BY table_name")
    meta["triggers"] = rows_of(conn, f"""
        SELECT trigger_name AS name, event_manipulation AS event, event_object_table AS t,
               action_timing AS timing
        FROM information_schema.triggers WHERE trigger_schema = DATABASE() ORDER BY trigger_name""")
    meta["routines"] = rows_of(conn, """
        SELECT routine_name AS name, routine_type AS kind FROM information_schema.routines
        WHERE routine_schema = DATABASE() ORDER BY routine_name""")
    meta["parameters"] = rows_of(conn, """
        SELECT specific_name AS routine, parameter_mode AS mode, parameter_name AS name,
               dtd_identifier AS typ
        FROM information_schema.parameters WHERE specific_schema = DATABASE() AND parameter_name IS NOT NULL
        ORDER BY specific_name, ordinal_position""")
    meta["transaction_types"] = rows_of(conn, "SELECT TransactionType AS code, Direction AS direction, Description AS description FROM TransactionType ORDER BY TransactionType")
    return meta


def table_order(tables: list[str], key_usage: list[dict]) -> list[str]:
    """Parents before children; ties in alphabetical order."""
    parents = defaultdict(set)
    for r in key_usage:
        if r["rt"] and r["rt"] != r["t"]:
            parents[r["t"]].add(r["rt"])
    ordered, remaining = [], sorted(tables)
    while remaining:
        ready = [t for t in remaining if parents[t] <= set(ordered)]
        if not ready:  # a cycle; keep going alphabetically rather than loop forever
            ready = remaining[:1]
        ordered.append(ready[0])
        remaining.remove(ready[0])
    return ordered


def check_documented(meta: dict) -> None:
    missing = []
    missing += [f"CHECK {c['name']}" for c in meta["checks"] if c["name"] not in CHECK_DESCRIPTIONS]
    missing += [f"view {v['name']}" for v in meta["views"] if v["name"] not in VIEW_DESCRIPTIONS]
    missing += [f"trigger {t['name']}" for t in meta["triggers"] if t["name"] not in TRIGGER_DESCRIPTIONS]
    missing += [f"routine {r['name']}" for r in meta["routines"] if r["name"] not in ROUTINE_DESCRIPTIONS]
    missing += [f"table {t['name']}" for t in meta["tables"] if not t["comment"]]
    missing += [f"column {c['t']}.{c['name']}" for c in meta["columns"]
                if not c["comment"] and c["t"] in {t["name"] for t in meta["tables"]}]
    if missing:
        raise SystemExit("Undocumented items (add a COMMENT in db/schema.sql or a description "
                         "in this script):\n  " + "\n  ".join(missing))


def column_rows(table: str, meta: dict) -> list[list]:
    pk = {r["c"] for r in meta["key_usage"] if r["t"] == table and r["name"] == "PRIMARY"}
    fk = {r["c"] for r in meta["key_usage"] if r["t"] == table and r["rt"]}
    kinds = {c["name"]: c["kind"] for c in meta["constraints"] if c["t"] == table}
    uk = {r["c"] for r in meta["key_usage"]
          if r["t"] == table and kinds.get(r["name"]) == "UNIQUE"}
    rows = []
    for c in (c for c in meta["columns"] if c["t"] == table):
        keys = [k for k, s in (("PK", pk), ("FK", fk), ("UK", uk)) if c["name"] in s]
        if "auto_increment" in c["extra"]:
            default = "auto increment"
        elif c["gen"]:
            default = f"generated ({'stored' if 'STORED' in c['extra'] else 'virtual'}): {clean_expression(c['gen'])}"
        else:
            default = c["dflt"] if c["dflt"] is not None else ""
        rows.append([f"`{c['name']}`", f"`{c['typ']}`", "yes" if c["nullable"] == "YES" else "no",
                     ", ".join(keys), default, c["comment"]])
    return rows


def constraint_lines(table: str, meta: dict) -> list[str]:
    lines = []
    usage = defaultdict(list)
    for r in meta["key_usage"]:
        if r["t"] == table:
            usage[r["name"]].append(r)
    kinds = {c["name"]: c["kind"] for c in meta["constraints"] if c["t"] == table}
    rules = {r["name"]: r for r in meta["fk_rules"]}
    pk = usage.get("PRIMARY", [])
    if pk:
        lines.append(f"- **Primary key:** ({', '.join(r['c'] for r in pk)})")
    for name in sorted(n for n, k in kinds.items() if k == "FOREIGN KEY"):
        cols = usage[name]
        rule = rules[name]
        lines.append(
            f"- **Foreign key `{name}`:** ({', '.join(r['c'] for r in cols)}) references "
            f"`{cols[0]['rt']}` ({', '.join(r['rc'] for r in cols)}); "
            f"on delete {rule['on_delete'].lower()}, on update {rule['on_update'].lower()}"
        )
    for name in sorted(n for n, k in kinds.items() if k == "UNIQUE"):
        lines.append(f"- **Unique `{name}`:** ({', '.join(r['c'] for r in usage[name])})")
    for chk in (c for c in meta["checks"] if c["t"] == table):
        lines.append(f"- **Check `{chk['name']}`:** {CHECK_DESCRIPTIONS[chk['name']]} "
                     f"Rule: `{clean_expression(chk['clause'])}`")
    implicit = {n for n, k in kinds.items()} | {"PRIMARY"}
    extra = defaultdict(list)
    for ix in meta["indexes"]:
        if ix["t"] == table and ix["non_unique"] == 1 and ix["name"] not in implicit:
            extra[ix["name"]].append(ix["c"])
    for name, cols in sorted(extra.items()):
        lines.append(f"- **Index `{name}`:** ({', '.join(cols)})")
    return lines


def build_document(conn) -> str:
    meta = load_metadata(conn)
    check_documented(meta)
    names = [t["name"] for t in meta["tables"]]
    comments = {t["name"]: t["comment"] for t in meta["tables"]}
    ordered = table_order(names, meta["key_usage"])
    ncols = defaultdict(int)
    for c in meta["columns"]:
        ncols[c["t"]] += 1

    out = ["# Data dictionary", ""]
    out += [
        "Generated by `scripts/generate_data_dictionary.py` from the live database, so it always "
        "matches `db/schema.sql`. Do not edit it by hand: change the `COMMENT` clauses in the "
        "schema (or the descriptions in the script) and generate it again.",
        "",
        f"The model has **{len(names)} tables**, **{len(meta['views'])} views**, "
        f"**{len(meta['triggers'])} trigger{'' if len(meta['triggers']) == 1 else 's'}** and "
        f"**{len(meta['routines'])} stored routine{'' if len(meta['routines']) == 1 else 's'}**. The logical design is in `docs/LOGICAL_MODEL.md` "
        "and the diagram in `docs/ERD.md`.",
        "",
        "Conventions used in the descriptions:",
        "",
        "- `Source: Sheet.Column` names the workbook column the value comes from.",
        "- `[inferred]` marks something the model adds that is not in the workbook.",
        "- `[derived]` marks a value computed from other columns; it cannot be written.",
        "- Types are MySQL column types. Keys: `PK` primary key, `FK` foreign key, `UK` unique key.",
        "",
        "## 1. Tables at a glance", "",
    ]
    out.append(md_table(["Table", "Columns", "Purpose"], [[f"[{t}](#{t.lower()})", ncols[t], comments[t]] for t in ordered]))

    out += ["", "## 2. Tables", ""]
    for t in ordered:
        out += [f"### {t}", "", comments[t], ""]
        out.append(md_table(["Column", "Type", "Null", "Key", "Default / generation", "Description"], column_rows(t, meta)))
        out += ["", "Constraints and indexes:", ""] + constraint_lines(t, meta) + [""]

    out += ["## 3. Reference data", "",
            "`TransactionType` is loaded by the schema. `Direction` fixes the sign of "
            "`InventoryTransaction.QuantityChange` for each type.", ""]
    out.append(md_table(["Code", "Direction", "Meaning"],
                        [[f"`{r['code']}`", r["direction"], r["description"]] for r in meta["transaction_types"]]))

    out += ["", "## 4. Views", "",
            "Nothing derived is stored. These views compute it from the ledger and the order tables.", ""]
    vcols = defaultdict(list)
    for c in meta["columns"]:
        vcols[c["t"]].append(c["name"])
    out.append(md_table(["View", "Purpose", "Columns"],
                        [[f"`{v['name']}`", VIEW_DESCRIPTIONS[v["name"]], ", ".join(vcols[v["name"]])] for v in meta["views"]]))

    out += ["", "## 5. Triggers", ""]
    out.append(md_table(["Trigger", "When", "Rules"],
                        [[f"`{t['name']}`", f"{t['timing']} {t['event']} on `{t['t']}`", TRIGGER_DESCRIPTIONS[t["name"]]] for t in meta["triggers"]]))
    if meta["routines"]:
        params = defaultdict(list)
        for p in meta["parameters"]:
            params[p["routine"]].append(f"{p['mode']} {p['name']} {p['typ']}")
        out += ["", "## 6. Stored routines", "",
                "Called by the triggers (and by the application when a routine is meant for it).", ""]
        out.append(md_table(["Routine", "Kind", "Parameters", "What it does"],
                            [[f"`{r['name']}`", r["kind"].lower(), "; ".join(params[r["name"]]),
                              ROUTINE_DESCRIPTIONS[r["name"]]] for r in meta["routines"]]))
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--check", action="store_true", help="exit with an error if the file is out of date")
    args = parser.parse_args()

    engine = make_engine()
    with engine.connect() as conn:
        document = build_document(conn)

    if args.check:
        current = args.output.read_text(encoding="utf-8") if args.output.exists() else ""
        if current != document:
            raise SystemExit(f"{args.output} is out of date. Run: python scripts/generate_data_dictionary.py")
        print(f"{args.output} is up to date.")
        return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(document, encoding="utf-8")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
