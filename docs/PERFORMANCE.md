# SQL performance: EXPLAIN and benchmark notes (DB-08)

Measured on the full synthetic ledger: 93,197 movements, 504 lots, 60 medications, MySQL 8.4 in Docker on a
laptop, warm cache, median of 9 runs (before) and 15 runs (after). Repeat with:

```bash
python scripts/benchmark_queries.py --runs 15 --explain docs/PERFORMANCE_EXPLAIN.md
```

The full `EXPLAIN ANALYZE` of every query is in `docs/PERFORMANCE_EXPLAIN.md` (after the change).

## Result

| Query | Before (ms) | After (ms) | Faster |
|---|---|---|---|
| reference clock | 6.2 | 0.3 | 20.7x |
| lot balance (one lot) | 1.3 | 0.5 | 2.6x |
| lot balance (all lots) | 143.2 | 57.6 | 2.5x |
| inventory summary (all) | 146.0 | 54.8 | 2.7x |
| inventory summary (one medication) | 145.4 | 53.5 | 2.7x |
| FEFO queue (one medication) | 19.4 | 3.4 | 5.7x |
| FEFO eligible (all) | 146.4 | 53.9 | 2.7x |
| expiring in 60 days | 150.4 | 52.1 | 2.9x |
| low stock | 152.2 | 54.2 | 2.8x |
| PO status (per order) | 2.7 | 2.8 | 1.0x |
| units on order | 7.0 | 1.1 | 6.4x |
| usage 30 days | 21.2 | 16.1 | 1.3x |
| reorder suggestion | 174.5 | 71.2 | 2.5x |
| inventory turnover | 167.6 | 70.2 | 2.4x |
| movements of a medication, last 30 days | 2.6 | 2.5 | 1.0x |
| movements of one lot | 3.9 | 4.2 | 0.9x |
| movements of one prescription | 0.3 | 0.3 | 1.0x |
| dispenses of one day | 1.4 | 1.6 | 0.9x |
| sp_dispense_fefo (50 units, rolled back) | 18.0 | 1.6 | 11.2x |

What was slow, and why:

1. **Every balance is a sum over the ledger.** `vw_batch_balance` adds `QuantityChange` for each lot, and the
   inventory summary, FEFO, low-stock, reorder and turnover views are built on it. The old index
   `(BatchID, TransactionTimestamp)` found the rows of a lot, but each row was then read from the table to get
   its quantity. Putting `QuantityChange` in the index makes the plan "Covering index lookup": the sum is read
   from the index alone. All those views went from about 145 ms to about 55 ms.
2. **The reference clock scanned the ledger.** `vw_reference_clock` is `MAX(TransactionTimestamp)` and almost
   every view and the FEFO procedure read it. With no index on the timestamp it took 6 ms per use; with one it is
   "Rows fetched before execution" (0.3 ms). The dispense procedure uses it several times, so it went from 18 to
   about 1.5 ms.

Both are in migration `0009`: `ix_txn_batch_time` is replaced by `ix_txn_batch_time_qty
(BatchID, TransactionTimestamp, QuantityChange)` (same first two columns, so nothing that used it is lost, and
it still serves the foreign key on `BatchID`), and `ix_txn_time (TransactionTimestamp)` is added. The plans are
pinned by `tests/db/test_indexes.py`.

## Cost of the indexes

Writes: the full workbook import (95,157 rows, with the ledger trigger that reads the lot balance for every
movement) took **42 s before and 28 s after**, because that balance read is now index-only. The extra index
adds a little to each insert, but not enough to show. The ledger is append-only, so there are no updates to
maintain. Size: one more index on a table of 93 thousand rows.

## Tried and rejected

* `(BatchID, QuantityChange)` as a separate index: it made the balances fast but changed the plan of "movements
  of a medication in the last 30 days" from 2.6 to 7.4 ms (the planner preferred it over the time index). Widening
  the existing index instead gave the same speed-up with no regression.
* `ix_txn_time` alone: fixes the clock and the dispense (18 to 6 ms) but leaves the balances at 145 ms.

## What is still about 50 to 70 ms, and why it is acceptable

* `vw_batch_balance`, the summary and the views over it still add up all 93 thousand rows each time they run
  (504 lots, about 14 ms to read them and the rest to group). That is the price of having no stored stock column
  (invariant 1). For a dashboard that reads the summary a few times a minute it is fine.
* `vw_inventory_summary` for **one** medication takes as long as for all 60: MySQL builds the balances of all
  lots first and filters afterwards (see its plan). If the application ever needs the summary of one medication
  many times per second, read `vw_fefo_queue` (3 ms) or sum that medication's lots directly (under 1 ms per lot). A
  summary table maintained by the application would break invariant 1 and is not proposed.
* The reorder and turnover views (70 ms) read the summary and the 30-day usage (16 ms); the usage scan is
  already a range scan on `ix_txn_time` over the 7,064 movements of the last 30 days.

## Lookups that were already fast

Single lot (0.5 ms), one prescription (0.3 ms, `ix_txn_rx`), one lot's history (4 ms for its 1,018 movements,
already in time order from the index), one day of dispenses (1.6 ms), one medication's recent movements (2.5 ms),
purchase order status (2.8 ms) and units on order (1.1 ms).
