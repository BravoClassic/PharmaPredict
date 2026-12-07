"""Time the core lookup and report queries on the loaded database (DB-08).

Usage:
    python scripts/benchmark_queries.py                    # 7 runs of every query, medians in ms
    python scripts/benchmark_queries.py --runs 15 --explain explain.md

Read-only: nothing is changed (the FEFO dispense runs inside a transaction that is rolled back).
The connection comes from the MYSQL_* settings of .env, like the other scripts.
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db import make_engine  # noqa: E402

# name -> SQL. ":med" is a medication that has many lots and movements (chosen at run time).
QUERIES = {
    "reference clock": "SELECT * FROM vw_reference_clock",
    "lot balance (one lot)": "SELECT * FROM vw_batch_balance WHERE BatchID = :batch",
    "lot balance (all lots)": "SELECT * FROM vw_batch_balance",
    "inventory summary (all)": "SELECT * FROM vw_inventory_summary",
    "inventory summary (one medication)": "SELECT * FROM vw_inventory_summary WHERE MedicationID = :med",
    "FEFO queue (one medication)": "SELECT * FROM vw_fefo_queue WHERE MedicationID = :med ORDER BY FefoRank",
    "FEFO eligible (all)": "SELECT * FROM vw_fefo_eligible",
    "expiring in 60 days": "SELECT * FROM vw_expiring_60d",
    "low stock": "SELECT * FROM vw_low_stock",
    "PO status (per order)": "SELECT * FROM vw_po_status",
    "units on order": "SELECT * FROM vw_units_on_order",
    "usage 30 days": "SELECT * FROM vw_usage_30d",
    "reorder suggestion": "SELECT * FROM vw_reorder_suggestion",
    "inventory turnover": "SELECT * FROM vw_inventory_turnover",
    "movements of a medication, last 30 days":
        "SELECT * FROM vw_transaction_detail WHERE MedicationID = :med AND TransactionTimestamp >= '2016-10-08'",
    "movements of one lot": "SELECT * FROM InventoryTransaction WHERE BatchID = :batch ORDER BY TransactionTimestamp",
    "movements of one prescription": "SELECT * FROM InventoryTransaction WHERE RxNumber = :rx",
    "dispenses of one day":
        "SELECT * FROM InventoryTransaction WHERE TransactionType = 'DISPENSE' "
        "AND TransactionTimestamp >= '2016-06-01' AND TransactionTimestamp < '2016-06-02'",
}


def pick_parameters(conn) -> dict:
    med = conn.execute(text(
        "SELECT b.MedicationID FROM InventoryBatch b JOIN InventoryTransaction t ON t.BatchID = b.BatchID "
        "GROUP BY b.MedicationID ORDER BY COUNT(*) DESC LIMIT 1")).scalar()
    batch = conn.execute(text(
        "SELECT t.BatchID FROM InventoryTransaction t GROUP BY t.BatchID ORDER BY COUNT(*) DESC LIMIT 1")).scalar()
    rx = conn.execute(text("SELECT RxNumber FROM InventoryTransaction WHERE RxNumber IS NOT NULL LIMIT 1 OFFSET 40000")).scalar()
    return {"med": med, "batch": batch, "rx": rx}


def time_query(engine, sql, params, runs):
    samples = []
    with engine.connect() as conn:
        conn.execute(text(sql), params).fetchall()  # warm-up, not counted
        for _ in range(runs):
            start = time.perf_counter()
            rows = conn.execute(text(sql), params).fetchall()
            samples.append((time.perf_counter() - start) * 1000)
        conn.rollback()
    return statistics.median(samples), min(samples), max(samples), len(rows)


def time_dispense(engine, params, runs):
    samples = []
    with engine.connect() as conn:
        pharmacy = conn.execute(text("SELECT PharmacyID FROM Pharmacy LIMIT 1")).scalar()
        employee = conn.execute(text("SELECT EmployeeID FROM Employee LIMIT 1")).scalar()
        for _ in range(runs):
            start = time.perf_counter()
            conn.execute(text("CALL sp_dispense_fefo(:ph, :med, 50, 'RXBENCH', :emp, NULL)"),
                         {"ph": pharmacy, "med": params["med"], "emp": employee}).fetchall()
            samples.append((time.perf_counter() - start) * 1000)
            conn.rollback()  # the movements are not kept
    return statistics.median(samples), min(samples), max(samples), 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--explain", type=Path, help="also write EXPLAIN ANALYZE of every query to this file")
    args = parser.parse_args()

    engine = make_engine()
    with engine.connect() as conn:
        params = pick_parameters(conn)
        conn.rollback()
        movements = conn.execute(text("SELECT COUNT(*) FROM InventoryTransaction")).scalar()
        conn.rollback()
    print(f"Ledger rows: {movements:,}. Medication {params['med']}, lot {params['batch']}. {args.runs} runs each.\n")
    print(f"{'query':44} {'median ms':>10} {'min':>8} {'max':>8} {'rows':>7}")
    results = {}
    for name, sql in QUERIES.items():
        results[name] = time_query(engine, sql, params, args.runs)
        median, low, high, n = results[name]
        print(f"{name:44} {median:10.1f} {low:8.1f} {high:8.1f} {n:7}")
    median, low, high, n = time_dispense(engine, params, args.runs)
    print(f"{'sp_dispense_fefo (50 units, rolled back)':44} {median:10.1f} {low:8.1f} {high:8.1f} {n:7}")

    if args.explain:
        parts = ["# EXPLAIN ANALYZE of the benchmark queries\n"]
        with engine.connect() as conn:
            for name, sql in QUERIES.items():
                plan = "\n".join(r[0] for r in conn.execute(text("EXPLAIN ANALYZE " + sql), params))
                parts.append(f"## {name}\n\n```sql\n{sql}\n```\n\n```\n{plan}\n```\n")
            conn.rollback()
        args.explain.write_text("\n".join(parts), encoding="utf-8")
        print(f"\nEXPLAIN ANALYZE written to {args.explain}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
