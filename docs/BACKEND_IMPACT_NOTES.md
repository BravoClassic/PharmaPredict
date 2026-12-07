# Schema changes that touch backend code (notes for review)

Context: the schema changes below were agreed on the database side while approving the logical model
(DB-02) and building the schema (DB-03 to DB-06). Each row says what changed, which backend files are
affected, and what is needed from the backend. Source of each item: `docs/ERD_AUDIT.md` (discrepancy IDs
in brackets).

## Status

The schema changes are **applied** (migrations `0001` to `0009`). The backend code that stopped working
was corrected, with the team's agreement, and is now tested against a real MySQL database
(`tests/db/test_backend_integration.py`):

| What | Where |
|---|---|
| The dispense no longer names `InventoryTransaction.ReceiptItemID` (item 1). Before this, `InventoryService.dispense` failed against the real schema with `Unknown column 'ReceiptItemID'`; the unit tests could not see it because they use a fake database. | `app/services.py`, `app/models.py` |
| FEFO candidates come from the database queue (`vw_fefo_queue ... ORDER BY FefoRank`), so there is one definition of the order (item 9). With an explicit dispense time, expiry and reception are judged at that time, as `sp_dispense_fefo` does. Before, a lot that had expired by the requested time was offered and then refused by the trigger. | `app/repositories.py`, `app/services.py` |
| The balance of a lot is read with a locking read, like the movement trigger, so a transaction with an older snapshot is not refused because of stale numbers. | `app/repositories.py` |
| A movement refused for a negative balance (MySQL 1644) is reported as `InsufficientStockError` instead of a raw database error (item 6). | `app/services.py` |
| `run_with_retry` repeats a whole transaction after a lock wait timeout (1205) or a deadlock (1213), as item 6 asks. The `dispense` command uses it. | `app/db.py`, `app/cli.py` |

Still to do in the backend tasks (BE-05, BE-07): receipt posting in the order described in item 8, and
using `run_with_retry` for every write service.

## Changes that require backend code edits

| # | Change | Backend files affected | Action needed |
|---|---|---|---|
| 1 | Remove `InventoryTransaction.ReceiptItemID` [D-08]. The link to the receipt item is read through `InventoryBatch.ReceiptItemID`. | `app/models.py` line 46 (`receipt_item_id` mapping). `app/services.py` line 67: the dispense `INSERT` names the column and writes `NULL`. | Drop the mapping and remove the column from that `INSERT` (and its `NULL` in `VALUES`). Without this the dispense fails with "unknown column" once the column is gone. `tests/test_services.py` does not assert on that column. |

## Changes with no impact on current backend code

These do not touch any file under `app/` or `tests/` today. They are listed so future backend work
(receipts, purchasing, reporting) uses the new shape.

| # | Change | Notes |
|---|---|---|
| 2 | `Medication` gains `InventoryUOM` and `PackageDescription` [D-02]. | Quantities in the ledger are in the medication's inventory unit. Show the unit next to quantities in the UI and services. `app/models.py` can map the two columns when needed. |
| 3 | `PharmacyMedication.LeadTimeDays` is removed; `Supplier` gains `SupplierType` and `StandardLeadTimeDays` [D-03, D-04]. | `vw_inventory_summary` stops returning `LeadTimeDays`. `InventoryRepository.inventory_summary` selects explicit columns and does not read it, so it keeps working. Lead time now comes from the supplier. |
| 4 | `Receipt.ReceiptDate` (`DATE`) becomes `ReceiptTimestamp` (`DATETIME`) [D-06]. | Not referenced in `app/` or `tests/`. Receipt posting (BE-05 / BE-07) should write a full timestamp. |
| 5 | `ReceiptItem` gains `PurchaseOrderID`, with composite foreign keys to both its receipt and its PO line [D-16]. | The database then rejects a received item whose PO line belongs to a different order than its receipt. No file under `app/` or `tests/` inserts into `ReceiptItem` today; only `scripts/import_workbook.py` does. Future receipt posting (BE-05 / BE-07) must supply the PO for each item; the value is the receipt's own purchase order. |
| 6 | The stock-movement trigger now **locks the lot** it is checking (`InventoryBatch` row `FOR UPDATE`, then a locking read of its ledger), migration `0002`. | Before, two movements posted at the same moment could both see the old balance and drive a lot negative (tested: balance 70, two dispenses of 50, final balance -30). Now the second one waits for the first and is rejected with `Inventory movement would create a negative batch balance`. `app/repositories.py` already uses `FOR UPDATE` on the lot, which is compatible. Things to know: keep posting transactions short, because a movement on a lot waits while another transaction on that lot is open; lock waits end with MySQL error 1205 after 50 seconds and deadlocks with 1213, so the service should retry on both; always take lot locks in the same order (FEFO order) when one dispense spans several lots. A full workbook import takes about 41 s instead of 23 s because of the locking reads. |
| 7 | The ledger is **append-only**: triggers refuse any `UPDATE` or `DELETE` on `InventoryTransaction` (migration `0003`), including `REPLACE` and `INSERT ... ON DUPLICATE KEY UPDATE`. | The backend only inserts movements today, so no current code is affected. A wrong movement must be corrected by posting a new `ADJUSTMENT_POS` or `ADJUSTMENT_NEG`, never by editing or deleting it. The error is `The ledger is append-only: ...` (SQLSTATE 45000). In production, give the application account only `SELECT` and `INSERT` on `InventoryTransaction`: triggers cannot stop `TRUNCATE` or `DROP`. |
| 8 | **Receiving rules** (migration `0004`): the database refuses receipts beyond the packages ordered, lots that differ from their purchase chain, a `RECEIPT` movement with the wrong quantity, a second `RECEIPT` for a lot, and `OPENING_BALANCE` on a received lot. | No current backend code writes receipts, so nothing breaks. Receipt posting (BE-05, BE-07) must insert in this order, in one transaction: (1) `ReceiptItem`, (2) the `InventoryBatch` with the medication, supplier, unit cost and received date of its order line and receipt, (3) the `RECEIPT` movement of **packages received x the order line `PackageSize`**. A duplicate receipt fails with `The lot already has its RECEIPT movement`; an over-receipt with `Received packages would exceed the packages ordered ...`. Both rules lock the row they check, so two simultaneous receipts of the same line are decided one after the other. |
| 9 | **FEFO in SQL** (migration `0005`): the view `vw_fefo_queue` and the procedure `sp_dispense_fefo`. | Nothing existing changes. `InventoryRepository.eligible_batches` orders `vw_fefo_eligible` by `ExpirationDate, BatchID`; the queue breaks ties on the expiration date by **received date** first (then lot id). With the current data there are no ties, so both give the same order, but to keep one definition of FEFO use `vw_fefo_queue ... ORDER BY FefoRank` (it also gives `QuantityAhead` and `CumulativeQuantity`, enough to allocate a request without a loop). `sp_dispense_fefo(pharmacy, medication, quantity, rx, employee, at)` is an alternative to the Python allocation in `InventoryService.dispense`: it posts the movements itself and returns them (`FefoRank, TransactionID, BatchID, LotNumber, ExpirationDate, QuantityDispensed`). It must be called **inside a transaction**; a request larger than the usable stock fails with `Insufficient stock: N requested, M available` and writes nothing. Pass `NULL` as the time to use the reference clock. |
| 10 | `vw_inventory_summary` has two new columns, `UsableQuantity` (lots not expired at the reference time) and `ExpiredQuantity`, and `vw_low_stock` compares the usable stock with the reorder point (migration `0006`). `EarliestActiveExpiration` now only looks at usable lots. | Nothing breaks: the old columns keep their names and positions, and `InventoryRepository.inventory_summary` selects explicit columns. With the current data there is no expired stock, so the values are the same as before. `InventorySummary` does not expose the new columns yet; add `usable_quantity` and `expired_quantity` when the dashboard needs to show expired stock (`QuantityOnHand = UsableQuantity + ExpiredQuantity`). |
| 11 | **Reporting views** (migration `0007`): `vw_po_status` is now **one row per purchase order** (`POStatus`); the per-line view is `vw_po_line_status` (adds `PackagesOutstanding`). New: `vw_usage_30d`, `vw_reorder_suggestion`, `vw_inventory_turnover`, `vw_transaction_detail`, `vw_receipt_item_units`. `vw_units_on_order` ignores stale back-orders (expected more than 30 days before the reference time) and gains `LinesOnOrder` and `EarliestExpectedDate`. `vw_low_stock` now compares usable stock **plus** valid on-order units with the reorder point. | No file under `app/` reads these views, so nothing breaks. For BE-08 (reorder recommendations) read `vw_reorder_suggestion` instead of recomputing: it has the usable stock, the units on order, the 30-day average usage and the suggested packages; `NeedsReorder` is the flag and a suggestion is only a proposal (invariant 7). For BE-09 (valuation and turnover) read `vw_inventory_turnover` and `vw_batch_balance`. With the loaded data, the 3 medications that were low on usable stock (Liraglutide, Azithromycin, Clonidine) each have an order on the way that brings them above the reorder point, so `vw_low_stock` is empty at the reference time. |
| 12 | `vw_reorder_suggestion` gains `BelowReorderPoint` (migration `0008`): usable stock alone at or below the reorder point, ignoring orders in flight. | `NeedsReorder` also counts the units on order. For the dashboard's "low stock" signal use `BelowReorderPoint`; for "buy now" use `NeedsReorder` / `SuggestedPackages`. The demo scenarios (MED012, MED033, MED040) are below their reorder point with an order in flight, so they show `BelowReorderPoint = 1` and `NeedsReorder = 0`. See `docs/DATA_VALIDATION.md`. |
| 13 | Ledger indexes (migration `0009`): `ix_txn_batch_time` is replaced by `ix_txn_batch_time_qty`, and `ix_txn_time` is added. | No code change. Balances and every view built on them are about 2.7 times faster, `sp_dispense_fefo` about 11 times, and the full import 42 s to 28 s. Numbers in `docs/PERFORMANCE.md`. Keep reading balances through the views; the lot-and-time lookups the old index served still use the new one. |

## Items that will follow once the decisions are closed

- **Importer** [D-09]: `scripts/import_workbook.py` was rewritten in DATA-03 for the workbook in
  `data/` and the current schema (see `docs/ETL_SPEC.md` and `docs/LOCAL_SETUP.md`). It replaces the
  earlier script, which no longer exists.
