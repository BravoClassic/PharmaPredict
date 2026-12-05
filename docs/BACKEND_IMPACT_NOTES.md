# Schema changes that touch backend code (notes for review)

Context: while approving the logical model (DB-02) the following changes to `db/schema.sql` were
agreed on the database side. Each row says what changes, which backend files are affected, and what
is needed from the backend. Nothing here has been applied to the schema yet; the DDL changes
happen in DB-03 / DB-04. Source of each item: `docs/ERD_AUDIT.md` (discrepancy IDs in brackets).

Please confirm or object to each item before the schema is changed.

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

## Items that will follow once the decisions are closed

- **Reporting views** [D-21, D-22]: `vw_po_status` is per PO line today and may be renamed to
  `vw_po_line_status`; `vw_low_stock` will change to use non-expired stock plus outstanding orders.
  Both are used by `db/smoke_checks.sql`, and `vw_po_status` by `scripts/import_workbook.py`.
  Backend code does not read either view today.
- **Importer** [D-09]: `scripts/import_workbook.py` expects a different workbook layout from the file
  in `data/` and will be reworked in DATA-02 / DATA-03.
