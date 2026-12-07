"""Collect demonstration evidence for the core database requirements (DOC-02).

Usage:
    python scripts/sql_evidence.py                       # writes docs/SQL_EVIDENCE.md
    python scripts/sql_evidence.py --json evidence.json  # also writes the data as JSON

Every item states a requirement, shows the SQL that demonstrates it and the real result on the loaded
database. Demonstrations that must be refused run inside a transaction that is rolled back, so the script
changes nothing. The connection comes from the MYSQL_* settings of .env, like the other scripts.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.db import make_engine  # noqa: E402

MAX_ROWS = 8


def fmt(value):
    if value is None:
        return "NULL"
    if hasattr(value, "isoformat"):
        return value.isoformat(sep=" ") if hasattr(value, "hour") else value.isoformat()
    if isinstance(value, float) or value.__class__.__name__ == "Decimal":
        return f"{float(value):,.4f}".rstrip("0").rstrip(".")
    return str(value)


class Evidence:
    def __init__(self, conn):
        self.conn = conn
        self.items = []

    def run(self, key, title, requirement, guarantee, tests, sql, params=None, note=None, limit=MAX_ROWS):
        """Run a query that must succeed and record its result."""
        result = self.conn.execute(text(sql), params or {})
        columns = list(result.keys())
        rows = result.fetchall()
        shown = [[fmt(v) for v in r] for r in rows[:limit]]
        self.items.append(dict(key=key, title=title, requirement=requirement, guarantee=guarantee, tests=tests, sql=sql.strip(),
                               columns=columns, rows=shown, total_rows=len(rows), note=note, refused=False))
        return rows

    def refuse(self, key, title, requirement, guarantee, tests, statements, note=None):
        """Run statements that the database must refuse, inside a transaction that is rolled back."""
        outcomes = []
        for sql, params in statements:
            self.conn.rollback()  # end the implicit transaction of the earlier queries
            tx = self.conn.begin()
            try:
                self.conn.execute(text(sql), params or {})
                outcomes.append((sql, "ACCEPTED (unexpected)"))
            except DBAPIError as exc:
                args = exc.orig.args
                outcomes.append((sql, f"Error {args[0]}: {args[1]}"))
            finally:
                tx.rollback()
        shown = []
        for (sql, params), (_, _) in zip(statements, outcomes):
            for name, value in (params or {}).items():  # show real values, not bind names
                literal = str(value) if isinstance(value, (int, float)) else "'" + fmt(value) + "'"
                sql = sql.replace(f":{name}", literal)
            shown.append(sql.strip())
        sql_text = "\n\n".join(shown)
        self.items.append(dict(key=key, title=title, requirement=requirement, guarantee=guarantee, tests=tests, sql=sql_text,
                               columns=["Statement", "Result"], rows=[[sh.split("\n")[0][:70], o] for sh, (_, o) in zip(shown, outcomes)],
                               total_rows=len(outcomes), note=note, refused=True,
                               all_refused=all(o.startswith("Error") for _, o in outcomes)))


def collect(conn) -> list[dict]:
    ev = Evidence(conn)
    clock = conn.scalar(text("SELECT AsOfTimestamp FROM vw_reference_clock"))
    pharmacy = conn.scalar(text("SELECT PharmacyID FROM Pharmacy LIMIT 1"))
    employee = conn.scalar(text("SELECT EmployeeID FROM Employee ORDER BY EmployeeID LIMIT 1"))

    ev.run("R1", "The balance of a lot is the sum of its signed movements",
           "R1. Stock on hand is derived from the ledger. No editable stock column exists.",
           "InventoryTransaction stores signed quantities; vw_batch_balance adds them up. No other table has a stock quantity column.",
           "tests/db/test_stock_rules.py; tests/db/test_importer.py (balance reconciliation)",
           """SELECT b.LotNumber, b.QuantityOnHand AS view_balance,
       (SELECT SUM(t.QuantityChange) FROM InventoryTransaction t WHERE t.BatchID = b.BatchID) AS ledger_sum
FROM vw_batch_balance b
ORDER BY b.QuantityOnHand DESC""", limit=5,
           note="The two columns are equal for every lot (checked below).")
    ev.run("R1b", "No stored stock column, and the view agrees with the ledger for every lot",
           "R1. (continued)", "The only quantity columns outside the ledger count packages or policy values; the check below compares all 504 lots.",
           "tests/db/test_importer.py",
           """SELECT
  (SELECT COUNT(*) FROM vw_batch_balance) AS lots,
  (SELECT COUNT(*) FROM vw_batch_balance b
    WHERE b.QuantityOnHand <> COALESCE((SELECT SUM(t.QuantityChange) FROM InventoryTransaction t WHERE t.BatchID = b.BatchID), 0)) AS lots_that_disagree,
  (SELECT COALESCE(GROUP_CONCAT(CONCAT(c.table_name, '.', c.column_name) SEPARATOR ', '), '(none)')
     FROM information_schema.columns c JOIN information_schema.tables t
       ON t.table_schema = c.table_schema AND t.table_name = c.table_name AND t.table_type = 'BASE TABLE'
    WHERE c.table_schema = DATABASE() AND c.column_name REGEXP 'QuantityOnHand|Stock|Balance') AS stored_stock_columns""")

    ev.run("R2", "Opening lots have no receipt link",
           "R2. Opening-inventory lots may have no purchase receipt, so that link is optional.",
           "InventoryBatch.ReceiptItemID is nullable and unique. SourceType is derived from it.",
           "tests/db/test_unique_keys.py; tests/db/test_scenarios.py",
           """SELECT SourceType, COUNT(*) AS lots, SUM(ReceiptItemID IS NULL) AS without_receipt_item
FROM InventoryBatch GROUP BY SourceType ORDER BY SourceType""")

    # R3: purchasing chain
    ri = conn.execute(text("SELECT ReceiptItemID, ReceiptID, PurchaseOrderID FROM ReceiptItem ORDER BY ReceiptItemID LIMIT 1")).one()
    other = conn.scalar(text("SELECT POItemID FROM vw_po_line_status WHERE PurchaseOrderID <> :po AND PackagesOutstanding > 0 ORDER BY POItemID LIMIT 1"), {"po": ri.PurchaseOrderID})
    full = conn.execute(text("""SELECT l.POItemID, l.PurchaseOrderID, (SELECT r.ReceiptID FROM Receipt r WHERE r.PurchaseOrderID = l.PurchaseOrderID LIMIT 1) AS ReceiptID
                                  FROM vw_po_line_status l WHERE l.LineStatus = 'RECEIVED' AND l.PackagesOutstanding = 0
                                    AND EXISTS (SELECT 1 FROM Receipt r WHERE r.PurchaseOrderID = l.PurchaseOrderID) ORDER BY l.POItemID LIMIT 1""")).one()
    ev.refuse("R3", "A received line must match an order line of the same order",
              "R3. Every order line belongs to one order, and a received item must reference a matching line.",
              "Composite foreign keys tie ReceiptItem to its receipt and to its order line through the same PurchaseOrderID; a trigger refuses receiving more than was ordered.",
              "tests/db/test_composite_keys.py; tests/db/test_receiving_rules.py",
              [("""INSERT INTO ReceiptItem (ReceiptItemID, ReceiptID, POItemID, PurchaseOrderID, PackagesReceived)
VALUES ('RCIDEMO1', :rid, :other, :po, 1)  -- open line of a different order, so only the composite key can refuse it""", dict(rid=ri.ReceiptID, other=other, po=ri.PurchaseOrderID)),
               ("""INSERT INTO ReceiptItem (ReceiptItemID, ReceiptID, POItemID, PurchaseOrderID, PackagesReceived)
VALUES ('RCIDEMO2', :rid, :poi, :po, 1)  -- line that is already fully received""", dict(rid=full.ReceiptID, poi=full.POItemID, po=full.PurchaseOrderID))])

    # R4: atomic, no negative balance, audit trail
    lot = conn.execute(text("""SELECT b.BatchID, b.QuantityOnHand FROM vw_batch_balance b
                                WHERE b.QuantityOnHand > 0 AND b.ExpirationDate > DATE(:clock) ORDER BY b.QuantityOnHand DESC LIMIT 1"""), {"clock": clock}).one()
    ev.refuse("R4", "A movement that would make a balance negative is refused",
              "R4. Stock movements are atomic, reject negative balances and leave an audit trail.",
              "The movement trigger locks the lot and checks the new balance before the row is written; the statement fails as a whole.",
              "tests/db/test_stock_rules.py; tests/db/test_movement_safety.py",
              [("""INSERT INTO InventoryTransaction (TransactionID, BatchID, TransactionType, QuantityChange, TransactionTimestamp, RxNumber, EmployeeID)
VALUES ('TXDEMO0001', :b, 'DISPENSE', :q, :t, 'RXDEMO', :e)  -- one unit more than the lot holds""",
                dict(b=lot.BatchID, q=-(int(lot.QuantityOnHand) + 1), t=clock, e=employee))],
              note="The attempt runs in a transaction that is rolled back, so the ledger is unchanged.")
    ev.run("R4b", "Every movement records who, what and when",
           "R4. (continued)", "Each ledger row carries its type, signed quantity, timestamp and employee, and rows cannot be edited.",
           "tests/db/test_ledger_immutability.py",
           """SELECT t.TransactionID, t.TransactionType, t.QuantityChange, t.TransactionTimestamp, t.EmployeeID
FROM InventoryTransaction t
ORDER BY t.TransactionTimestamp DESC, t.TransactionID DESC""", limit=5)
    tx = conn.scalar(text("SELECT TransactionID FROM InventoryTransaction ORDER BY TransactionID LIMIT 1"))
    ev.refuse("R4c", "The ledger cannot be edited or deleted",
              "R4. (continued)", "Triggers refuse any UPDATE or DELETE of a ledger row. A mistake is corrected by posting an adjustment.",
              "tests/db/test_ledger_immutability.py",
              [("UPDATE InventoryTransaction SET QuantityChange = QuantityChange WHERE TransactionID = :t", dict(t=tx)),
               ("DELETE FROM InventoryTransaction WHERE TransactionID = :t", dict(t=tx))])

    # R5: FEFO
    ev.run("R5", "FEFO queue: expired lots and lots without stock are excluded",
           "R5. First-expired, first-out dispensing excludes expired lots and lots without positive balance.",
           "vw_fefo_queue ranks only eligible lots by expiration date, then received date, then lot.",
           "tests/db/test_fefo.py; tests/db/test_usable_stock.py",
           """SELECT MedicationID, LotNumber, ExpirationDate, QuantityOnHand, FefoRank, CumulativeQuantity
FROM vw_fefo_queue
WHERE MedicationID = (SELECT MedicationID FROM vw_fefo_queue GROUP BY MedicationID ORDER BY COUNT(*) DESC, MedicationID LIMIT 1)
ORDER BY FefoRank""")
    ev.run("R5b", "No lot in the queue is expired or empty",
           "R5. (continued)", "The queue is built from the same rule as the usable-stock figures.",
           "tests/db/test_fefo.py",
           """SELECT (SELECT COUNT(*) FROM vw_fefo_queue) AS lots_in_queue,
       (SELECT COUNT(*) FROM vw_fefo_queue q CROSS JOIN vw_reference_clock c
         WHERE q.QuantityOnHand <= 0 OR q.ExpirationDate <= DATE(c.AsOfTimestamp)) AS expired_or_empty_in_queue""")
    q = conn.execute(text("""SELECT q.MedicationID, q.QuantityOnHand + 5 AS qty FROM vw_fefo_queue q
                              WHERE q.FefoRank = 1 AND EXISTS (SELECT 1 FROM vw_fefo_queue q2 WHERE q2.MedicationID = q.MedicationID AND q2.FefoRank = 2)
                              ORDER BY q.MedicationID LIMIT 1""")).one()
    conn.rollback()
    tx = conn.begin()
    try:
        res = conn.execute(text("CALL sp_dispense_fefo(:p, :m, :q, 'RXDEMO', :e, NULL)"), dict(p=pharmacy, m=q.MedicationID, q=int(q.qty), e=employee))
        cols = list(res.keys())
        rows = [[fmt(v) for v in r] for r in res.fetchall()]
    finally:
        tx.rollback()
    ev.items.append(dict(key="R5c", title="Atomic FEFO dispense across two lots", requirement="R5. (continued)",
                         guarantee="sp_dispense_fefo takes the stock from the lots in queue order and posts one movement per lot, all or nothing.",
                         tests="tests/db/test_fefo.py", sql=f"CALL sp_dispense_fefo('{pharmacy}', '{q.MedicationID}', {int(q.qty)}, 'RXDEMO', '{employee}', NULL);",
                         columns=cols, rows=rows, total_rows=len(rows), refused=False,
                         note="The request is five units larger than the first lot, so the procedure takes from two lots. The transaction is rolled back afterwards."))

    # R6 units
    ev.run("R6", "Package units are never mixed with inventory units",
           "R6. Orders and receipts count packages; the ledger counts inventory units.",
           "PackageSize on each order line converts packages to units; the RECEIPT movement must equal packages times that size.",
           "tests/db/test_receiving_rules.py",
           """SELECT u.ReceiptItemID, u.PackagesReceived, u.PackageSize, u.UnitsReceived,
       (SELECT t.QuantityChange FROM InventoryBatch b JOIN InventoryTransaction t ON t.BatchID = b.BatchID AND t.TransactionType = 'RECEIPT'
         WHERE b.ReceiptItemID = u.ReceiptItemID) AS receipt_movement
FROM vw_receipt_item_units u ORDER BY u.ReceiptItemID""", limit=5)

    # R7
    ev.run("R7", "System suggestions are proposals only",
           "R7. Purchases and adjustments suggested by the system require explicit human approval.",
           "vw_reorder_suggestion only reads data and proposes packages. Approval is enforced by the application layer in Phase III; the database cannot enforce it alone.",
           "tests/db/test_reporting_views.py",
           """SELECT MedicationID, DisplayName, UsableQuantity, UnitsOnOrder, ReorderPoint, BelowReorderPoint, NeedsReorder, SuggestedPackages
FROM vw_reorder_suggestion WHERE BelowReorderPoint = 1 ORDER BY MedicationID""",
           note="The three medications below their reorder point already have an order in flight, so no new purchase is suggested.")

    # R8
    ev.run("R8", "Scenario metadata are not operating stock",
           "R8. Scenario metadata are synthetic test fixtures.",
           "No stock, valuation or reorder view reads ScenarioMetadata.",
           "tests/db/test_scenarios.py",
           """SELECT COUNT(*) AS views_that_read_ScenarioMetadata,
       (SELECT COUNT(*) FROM ScenarioMetadata) AS scenario_rows
FROM information_schema.views
WHERE table_schema = DATABASE() AND view_definition LIKE '%ScenarioMetadata%'""")

    # Constraints
    poi = conn.scalar(text("SELECT POItemID FROM PurchaseOrderItem ORDER BY POItemID LIMIT 1"))
    ev.refuse("R9", "Invalid values are refused by constraints",
              "Integrity. Keys, uniqueness and value rules reject invalid data.",
              "PRIMARY KEY, UNIQUE, FOREIGN KEY and CHECK constraints.",
              "tests/db/test_primary_keys.py; test_unique_keys.py; test_foreign_keys.py; test_check_constraints.py",
              [("UPDATE PurchaseOrderItem SET UnitCost = -1 WHERE POItemID = :p  -- CHECK: cost not negative", dict(p=poi)),
               ("UPDATE PurchaseOrderItem SET PackagesOrdered = 0 WHERE POItemID = :p  -- CHECK: at least one package", dict(p=poi)),
               ("INSERT INTO Medication (MedicationID, NDCNumber, GenericName, Strength, DosageForm, ManufacturerID, InventoryUOM, PackageSize, PackageDescription) "
                "SELECT 'MEDDEMO', NDCNumber, 'x', 'x', 'x', ManufacturerID, InventoryUOM, PackageSize, 'x' FROM Medication LIMIT 1  -- UNIQUE: repeated NDC", {}),
               ("INSERT INTO PurchaseOrder (PurchaseOrderID, SupplierID, PharmacyID, OrderedByEmployeeID, OrderDate) VALUES ('PODEMO', 'NOSUCH', :p, :e, '2016-01-01')  -- FOREIGN KEY",
                dict(p=pharmacy, e=employee))])

    # Reports
    ev.run("R10", "Inventory valuation", "Reporting. Inventory value by medication and in total.",
           "Value is quantity on hand times the unit cost of each lot, summed per medication.", "tests/db/test_reporting_views.py",
           """SELECT MedicationID, DisplayName, QuantityOnHand, UsableQuantity, InventoryValue
FROM vw_inventory_summary ORDER BY InventoryValue DESC""", limit=5)
    ev.run("R10b", "Total inventory value", "Reporting. (continued)", "Adds the value of every lot.", "tests/db/test_reporting_views.py",
           "SELECT COUNT(*) AS medications, SUM(InventoryValue) AS total_inventory_value FROM vw_inventory_summary")
    ev.run("R11", "Purchase order status", "Reporting. Status of every order from its receipts.",
           "OPEN when nothing was received, PARTIAL while packages are outstanding, RECEIVED when everything arrived.", "tests/db/test_reporting_views.py",
           "SELECT POStatus, COUNT(*) AS orders, SUM(PackagesOutstanding) AS packages_outstanding FROM vw_po_status GROUP BY POStatus ORDER BY POStatus")
    ev.run("R12", "Expiring lots", "Reporting. Lots that expire within 60 days of the reference time.",
           "vw_expiring_60d lists eligible lots near expiration.", "tests/db/test_fefo.py",
           "SELECT MedicationID, LotNumber, ExpirationDate, QuantityOnHand FROM vw_expiring_60d ORDER BY ExpirationDate")
    ev.run("R13", "Turnover and days of supply", "Reporting. How fast each medication moves.",
           "Cost dispensed in 30 days, annualized, over the current inventory value; usable units over average daily use.", "tests/db/test_reporting_views.py",
           """SELECT MedicationID, DisplayName, UnitsDispensed30d, ROUND(DaysOfSupply, 1) AS days_of_supply, ROUND(AnnualizedTurnover, 1) AS annualized_turnover
FROM vw_inventory_turnover WHERE AnnualizedTurnover IS NOT NULL ORDER BY AnnualizedTurnover DESC""", limit=5)
    return ev.items


def to_markdown(items: list[dict], conn) -> str:
    version, database, rows = conn.execute(text(
        "SELECT VERSION(), DATABASE(), (SELECT COUNT(*) FROM InventoryTransaction)")).one()
    out = ["# SQL evidence for the core database requirements (DOC-02)", "",
           f"Collected from database `{database}` on MySQL {version} with {rows:,} ledger movements, by "
           "`python scripts/sql_evidence.py`. Demonstrations that must be refused run inside a transaction that is "
           "rolled back. Results show at most eight rows.", "",
           "| Item | Requirement | Result |", "|---|---|---|"]
    for it in items:
        status = ("all refused" if it.get("all_refused") else "NOT REFUSED") if it["refused"] else f"{it['total_rows']} row(s)"
        out.append(f"| {it['key']} | {it['title']} | {status} |")
    for it in items:
        out += ["", f"## {it['key']}. {it['title']}", "", f"**Requirement.** {it['requirement']}", "", f"**How the database guarantees it.** {it['guarantee']}", "",
                f"**Tests.** {it['tests']}", "", "```sql", it["sql"], "```", ""]
        if it.get("note"):
            out += [f"*{it['note']}*", ""]
        out.append("| " + " | ".join(it["columns"]) + " |")
        out.append("|" + "---|" * len(it["columns"]))
        for r in it["rows"]:
            out.append("| " + " | ".join(c.replace("|", "\\|") for c in r) + " |")
        if not it["refused"] and it["total_rows"] > len(it["rows"]):
            out += ["", f"*{it['total_rows'] - len(it['rows'])} more row(s) not shown.*"]
    out += ["", "## Screenshots", "",
            "The results above are text captures of the SQL client. Screenshots of the application forms and reports belong to the interface track (UI-13) and the final presentation.", ""]
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "SQL_EVIDENCE.md")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    engine = make_engine()
    with engine.connect() as conn:
        items = collect(conn)
        markdown = to_markdown(items, conn)
        conn.rollback()
    args.out.write_text(markdown, encoding="utf-8")
    if args.json:
        args.json.write_text(json.dumps(items, indent=1, default=str), encoding="utf-8")
    bad = [i["key"] for i in items if i["refused"] and not i.get("all_refused")]
    print(f"Wrote {args.out} ({len(items)} items).")
    if bad:
        print("NOT REFUSED:", ", ".join(bad))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
