"""Chronological back-test of two simple demand baselines on the dispensing history (AN-01).

Usage:
    python scripts/forecast_baseline.py              # prints the result
    python scripts/forecast_baseline.py --out FILE   # also writes it as Markdown

Method: monthly units dispensed per medication, complete months only. For each month of the test period the
forecast uses only earlier months (no look-ahead): "last month" repeats the previous month, "3-month average"
averages the previous three. The error is the weighted absolute percentage error (sum of absolute errors over
sum of actual units). Read-only.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db import make_engine  # noqa: E402

TEST_MONTHS = ["2016-07", "2016-08", "2016-09", "2016-10"]


def monthly(engine) -> pd.DataFrame:
    sql = """SELECT MedicationID, DATE_FORMAT(TransactionTimestamp, '%Y-%m') AS month, -SUM(QuantityChange) AS units
             FROM vw_transaction_detail WHERE TransactionType = 'DISPENSE' GROUP BY MedicationID, month"""
    with engine.connect() as conn:
        frame = pd.read_sql(text(sql), conn)
        conn.rollback()
    table = frame.pivot(index="month", columns="MedicationID", values="units").fillna(0)
    return table.loc["2015-11":"2016-10"]  # complete months only (the first and last month are partial)


def score(table: pd.DataFrame) -> dict:
    out = {}
    for name in ("last month", "3-month average"):
        err = act = 0.0
        for month in TEST_MONTHS:
            past = table.loc[:month].iloc[:-1]
            forecast = past.iloc[-1] if name == "last month" else past.iloc[-3:].mean()
            err += (table.loc[month] - forecast).abs().sum()
            act += table.loc[month].sum()
        out[name] = err / act
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    table = monthly(make_engine())
    overall = score(table)
    seasonal = {m: score(table[[m]]) for m in ("MED012", "MED028")}
    lines = [f"Complete months: {table.index[0]} to {table.index[-1]} ({len(table)}); medications: {table.shape[1]}; test months: {', '.join(TEST_MONTHS)}.", "",
             "| Series | Last month | 3-month average |", "|---|---|---|",
             f"| All 60 medications | {overall['last month']:.1%} | {overall['3-month average']:.1%} |"]
    for m, s in seasonal.items():
        lines.append(f"| {m} (seasonal scenario) | {s['last month']:.1%} | {s['3-month average']:.1%} |")
    text_out = "\n".join(lines)
    print(text_out)
    if args.out:
        args.out.write_text(text_out + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
