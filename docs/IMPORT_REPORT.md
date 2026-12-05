# Import and reconciliation report (DATA-03)

- **Result:** RECONCILED. The database matches the workbook.
- **Workbook:** `Hinkle_Pharmacy_Synthetic_Dataset.xlsx`
- **SHA-256:** `adf1a6688a296e63d0916dc4172b028c771634c0128ca2c33b215c305ca16ba8`
- **Database:** MySQL 8.4.13, schema `pharmapredict`
- **Run at:** 2026-12-05 13:23
- **Validation:** accepted, 2 warning(s)

Produced by `scripts/import_workbook.py` as defined in `docs/ETL_SPEC.md`. Every expected value is computed from the workbook; nothing is typed in by hand. The comparison ran inside the load transaction, so data that did not match would have been rolled back.

## 1. Rows per table

| Table | In workbook | Inserted | Unchanged | Extra in database | In database | Status |
|---|---|---|---|---|---|---|
| `Manufacturer` | 6 | 6 | 0 | 0 | 6 | ok |
| `Medication` | 60 | 60 | 0 | 0 | 60 | ok |
| `Pharmacy` | 1 | 1 | 0 | 0 | 1 | ok |
| `PharmacyMedication` | 60 | 60 | 0 | 0 | 60 | ok |
| `Supplier` | 6 | 6 | 0 | 0 | 6 | ok |
| `Employee` | 5 | 5 | 0 | 0 | 5 | ok |
| `PurchaseOrder` | 262 | 262 | 0 | 0 | 262 | ok |
| `PurchaseOrderItem` | 373 | 373 | 0 | 0 | 373 | ok |
| `Receipt` | 295 | 295 | 0 | 0 | 295 | ok |
| `ReceiptItem` | 380 | 380 | 0 | 0 | 380 | ok |
| `InventoryBatch` | 504 | 504 | 0 | 0 | 504 | ok |
| `InventoryTransaction` | 93,197 | 93,197 | 0 | 0 | 93,197 | ok |
| `ScenarioMetadata` | 8 | 8 | 0 | 0 | 8 | ok |
| **Total** | 95,157 | 95,157 | 0 | 0 | 95,157 | |

`TransactionType` (7 codes) comes from the migration and is not part of this count.

## 2. Foreign keys (20)

Rows whose reference points to nothing. Every count must be 0.

| Constraint | Child columns | Parent | Orphans | Status |
|---|---|---|---|---|
| `fk_batch_medication` | `InventoryBatch` (MedicationID) | `Medication` (MedicationID) | 0 | ok |
| `fk_batch_pharmacy` | `InventoryBatch` (PharmacyID) | `Pharmacy` (PharmacyID) | 0 | ok |
| `fk_batch_receipt_item` | `InventoryBatch` (ReceiptItemID) | `ReceiptItem` (ReceiptItemID) | 0 | ok |
| `fk_batch_supplier` | `InventoryBatch` (SupplierID) | `Supplier` (SupplierID) | 0 | ok |
| `fk_medication_manufacturer` | `Medication` (ManufacturerID) | `Manufacturer` (ManufacturerID) | 0 | ok |
| `fk_pm_medication` | `PharmacyMedication` (MedicationID) | `Medication` (MedicationID) | 0 | ok |
| `fk_pm_pharmacy` | `PharmacyMedication` (PharmacyID) | `Pharmacy` (PharmacyID) | 0 | ok |
| `fk_po_employee` | `PurchaseOrder` (OrderedByEmployeeID) | `Employee` (EmployeeID) | 0 | ok |
| `fk_po_pharmacy` | `PurchaseOrder` (PharmacyID) | `Pharmacy` (PharmacyID) | 0 | ok |
| `fk_po_supplier` | `PurchaseOrder` (SupplierID) | `Supplier` (SupplierID) | 0 | ok |
| `fk_poi_medication` | `PurchaseOrderItem` (MedicationID) | `Medication` (MedicationID) | 0 | ok |
| `fk_poi_order` | `PurchaseOrderItem` (PurchaseOrderID) | `PurchaseOrder` (PurchaseOrderID) | 0 | ok |
| `fk_receipt_employee` | `Receipt` (ReceivedByEmployeeID) | `Employee` (EmployeeID) | 0 | ok |
| `fk_receipt_order` | `Receipt` (PurchaseOrderID) | `PurchaseOrder` (PurchaseOrderID) | 0 | ok |
| `fk_ri_po_item` | `ReceiptItem` (POItemID, PurchaseOrderID) | `PurchaseOrderItem` (POItemID, PurchaseOrderID) | 0 | ok |
| `fk_ri_receipt` | `ReceiptItem` (ReceiptID, PurchaseOrderID) | `Receipt` (ReceiptID, PurchaseOrderID) | 0 | ok |
| `fk_scenario_medication` | `ScenarioMetadata` (MedicationID) | `Medication` (MedicationID) | 0 | ok |
| `fk_txn_batch` | `InventoryTransaction` (BatchID) | `InventoryBatch` (BatchID) | 0 | ok |
| `fk_txn_employee` | `InventoryTransaction` (EmployeeID) | `Employee` (EmployeeID) | 0 | ok |
| `fk_txn_type` | `InventoryTransaction` (TransactionType) | `TransactionType` (TransactionType) | 0 | ok |

## 3. Ledger by movement type

| Type | Rows (workbook) | Rows (database) | Quantity (workbook) | Quantity (database) | Status |
|---|---|---|---|---|---|
| `ADJUSTMENT_NEG` | 18 | 18 | -34 | -34 | ok |
| `ADJUSTMENT_POS` | 14 | 14 | 31 | 31 | ok |
| `DAMAGE` | 28 | 28 | -28 | -28 | ok |
| `DISPENSE` | 92,629 | 92,629 | -4,765,744 | -4,765,744 | ok |
| `EXPIRATION` | 4 | 4 | -10,897 | -10,897 | ok |
| `OPENING_BALANCE` | 124 | 124 | 1,348,586 | 1,348,586 | ok |
| `RECEIPT` | 380 | 380 | 3,942,102 | 3,942,102 | ok |

## 4. Balances, value and lots

| Check | Expected (workbook) | Found (database) | Status |
|---|---|---|---|
| Balance of every lot (vw_batch_balance) equals the workbook ledger sum | 504 lots equal | 504 equal, 0 different | ok |
| No lot has a negative balance | 0 | 0 | ok |
| Total inventory value equals the workbook (balance x unit cost) | 504,943.6995 | 504,943.6995 | ok |
| Lots by origin (SourceType): opening / received | 124 / 380 | 124 / 380 | ok |
| Reference clock equals the latest transaction time | 2016-11-07 20:55:35 | 2016-11-07 20:55:35 | ok |

## 5. Warnings from the validation

| Rule | Where | Detail |
|---|---|---|
| W-03 | Purchase_Order_Item row 373, `PO_Item_ID` | no receipt yet (open order) (POI000372) |
| W-03 | Purchase_Order_Item row 374, `PO_Item_ID` | no receipt yet (open order) (POI000373) |

Warnings do not stop a load. They are listed so they stay visible.
