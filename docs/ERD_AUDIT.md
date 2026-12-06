# ERD audit and discrepancy log (DB-01)

Scope: the 14 entities of the physical model in `db/schema.sql` (commit `107fd91`),
audited against the synthetic workbook and the project business invariants.

- **Source of truth for the source side:** the workbook's 11 operational/demo sheets and its
  `Data_Dictionary` sheet. Facts below come from `docs/DATA_PROFILE.md` (DATA-01) and from
  cardinality queries run on the same file.
- **About the ERD:** the repository had **no ER diagram** when this audit started. A physical ERD
  was created during DB-01 from `db/schema.sql` as it was then (physical model v0), and this audit
  was checked against it: its 14 entities, every column with its type and `PK`/`FK`/`UK` marks, and
  its 21 relationships matched the DDL exactly (verified by parsing both files). That v0 diagram is
  in git history (commit `cebc042`). In DB-03 the schema and `docs/ERD.md` were updated to the
  approved model (v1.0, 20 relationships), so `docs/ERD.md` now shows the corrected design.
- **Limit of this audit:** nothing was executed against MySQL yet; checks on the schema are by
  reading the DDL.
- **Status values:** `SOURCE` = entity or field exists in the workbook; `INFERRED` = introduced by
  the physical model, not present in the workbook; `DERIVED` = computable from other data.

## 1. Entity review (14 of 14)

| # | Entity | Workbook origin | Status | Verdict |
|---|---|---|---|---|
| 1 | Manufacturer | text column `Medication.Manufacturer` | INFERRED | Reasonable normalization (6 values, 6 to 14 medications each). Surrogate `INT` key is new. |
| 2 | Medication | `Medication` | SOURCE | Loses `Inventory_UOM` and `Package_Description`; stores derived `DisplayName` (D-01, D-02). |
| 3 | Pharmacy | `Pharmacy_Location` | SOURCE | Matches. One row (`LOC001`). |
| 4 | PharmacyMedication | `Medication.Reorder_Point`, `Target_Days_On_Hand` | INFERRED | Splits per-site policy out of Medication. `LeadTimeDays` has no source (D-03). |
| 5 | Supplier | `Supplier` | SOURCE | Loses `Supplier_Type`, `Standard_Lead_Time_Days` (D-04). |
| 6 | Employee | `Employee` | SOURCE | Matches. |
| 7 | PurchaseOrder | `Purchase_Order` | SOURCE | `PharmacyID` is inferred; ordering employee is dropped on import (D-05, D-12). |
| 8 | PurchaseOrderItem | `Purchase_Order_Item` | SOURCE | Matches, including the package-size snapshot and the `(PO, Line)` unique key. |
| 9 | Receipt | `Receipt` | SOURCE | Source is a timestamp; schema keeps only a date (D-06). |
| 10 | ReceiptItem | `Receipt_Item` | SOURCE | Same-PO consistency with its receipt is not enforced (D-16). |
| 11 | InventoryBatch | `Inventory_Batch` | SOURCE | `SourceType` is inferred; redundant lineage fields are not enforced (D-07, D-17). |
| 12 | TransactionType | the 7 values in `Transaction_Type` | INFERRED | All 7 observed types are covered. `Direction` and `Description` are inferred (D-10). |
| 13 | InventoryTransaction | `Inventory_Transaction` | SOURCE | `ReceiptItemID` is inferred and redundant (D-08). |
| 14 | ScenarioMetadata | `Scenario_Metadata` | SOURCE | Matches. Description length is 255 vs 300 in the dictionary (D-24). |

## 2. Relationship cardinalities

All 21 relationships of the v0 diagram, in the same order. "Observed" is the
min to max number of child rows per parent in the workbook; "Schema" is what the DDL enforces.

| # | Relationship (diagram label) | Observed | Schema | Verdict |
|---|---|---|---|---|
| 1 | Manufacturer 1 : N Medication ("makes") | 6 to 14 | FK, required | ok |
| 2 | Medication 1 : N PharmacyMedication ("stocking policy") | 1 per medication | composite PK + FK | ok |
| 3 | Pharmacy 1 : N PharmacyMedication ("stocking policy") | 60 for the single site | composite PK + FK | ok |
| 4 | Supplier 1 : N PurchaseOrder ("receives") | 5 to 185 | FK, required | ok |
| 5 | Pharmacy 1 : N PurchaseOrder ("places") | not in source (all 262 assumed `LOC001`) | FK, required | INFERRED (D-12) |
| 6 | Employee 0..1 : N PurchaseOrder ("orders") | 32 to 230 (2 of 5 employees) | FK, nullable | schema looser than source (D-05) |
| 7 | PurchaseOrder 1 : N PurchaseOrderItem ("has lines") | 1 to 4 lines | FK + unique `(PO, Line)` + unique `(PO, Medication)` | ok. The `(PO, Medication)` unique key is stricter than the source dictionary; the data has 0 duplicates. |
| 8 | Medication 1 : N PurchaseOrderItem ("ordered as") | 58 of 60 medications are ordered | FK, required | ok |
| 9 | PurchaseOrder 1 : N Receipt ("delivered by") | 0 to 3 (261 of 262 POs) | FK, required | ok (partial receipts allowed) |
| 10 | Employee 1 : N Receipt ("receives") | 66 to 144 (3 of 5 employees) | FK, required | ok |
| 11 | Receipt 1 : N ReceiptItem ("has lines") | 1 to 4 | FK, required | ok |
| 12 | PurchaseOrderItem 1 : N ReceiptItem ("fulfilled by") | 0 to 2 (371 of 373 lines) | FK, no unique | ok (must not be unique) |
| 13 | ReceiptItem 0..1 : 0..1 InventoryBatch ("creates lot") | exactly 1 lot per received item; 124 lots have none (opening) | FK nullable + unique | ok |
| 14 | Medication 1 : N InventoryBatch ("lots of") | 3 to 18 | FK, required | ok |
| 15 | Supplier 1 : N InventoryBatch ("supplies") | 8 to 381 | FK, required | ok |
| 16 | Pharmacy 1 : N InventoryBatch ("holds") | 504 (single site) | FK, required | ok |
| 17 | InventoryBatch 1 : N InventoryTransaction ("ledger") | 1 to 1018 | FK, required | ok |
| 18 | TransactionType 1 : N InventoryTransaction ("classifies") | 4 to 92,629 per type (7 types) | FK, required | ok |
| 19 | ReceiptItem 0..1 : N InventoryTransaction ("inferred link") | no such link in source; each received lot has one `RECEIPT` row | FK, nullable | INFERRED and redundant (D-08) |
| 20 | Employee 1 : N InventoryTransaction ("performs") | 357 to 27,725 (all 5 employees) | FK, required | ok |
| 21 | Medication 1 : N ScenarioMetadata ("test fixture") | 0 to 2 (7 of 60 medications) | composite PK + FK | ok |

Cross-table equalities that hold in the data but are not enforced by the schema:
batch supplier equals PO supplier (0 violations), batch date equals receipt date (0), batch cost
equals PO line cost (0), batch medication equals PO line medication (0), `RECEIPT` ledger
timestamp, quantity and employee equal the receipt's (0 mismatches), and every receipt item has
exactly one `RECEIPT` ledger row (380 of 380).

## 3. Discrepancy log

Severity: **High** = breaks an invariant or the import; **Medium** = loses source data or leaves
a rule unenforced; **Low** = cosmetic or documentation.

Resolution status: **ACCEPTED** = explicit decision in DB-02; **PROPOSED** = default applied in `docs/LOGICAL_MODEL.md`, to confirm; **DEFERRED** = settled later in the named task; **DOCUMENTED** = no model change.

| ID | Sev. | Entity.field | Finding | Evidence | Proposed resolution | Decide in | Resolution (DB-02) |
|---|---|---|---|---|---|---|---|
| D-01 | Med | Medication.DisplayName | Stored `NOT NULL`, but the source derives it (`Generic_Name \|\| ' ' \|\| Strength`). Storing it duplicates data and can drift. | Dictionary: "derived, not stored". | Make it a generated column or expose it in a view; stop importing it as a source field. | DB-02 | PROPOSED: derived value (generated column); to confirm. See `LOGICAL_MODEL.md` §1. |
| D-02 | **High** | Medication (missing `InventoryUOM`, `PackageDescription`) | The unit of measure is dropped. Invariant 6 (do not mix package and inventory units) cannot be expressed without it. | 7 UOM values; all quantities are "in the drug's Inventory_UOM". | Add `InventoryUOM` (and `PackageDescription`) to `Medication`; consider a `CHECK` or a small lookup table. | DB-02 | ACCEPTED (decision 1, option A): add `InventoryUOM` and `PackageDescription`. |
| D-03 | **High** | PharmacyMedication.LeadTimeDays | `NOT NULL CHECK > 0`, but the workbook has no per-medication lead time; only `Supplier.Standard_Lead_Time_Days` (1 to 3). The importer cannot fill it. | `Medication` sheet has no lead-time column. | Decide: make it nullable, or drop it and use the supplier lead time in reorder logic. | DB-02 | ACCEPTED (decision 2, option A): remove `PharmacyMedication.LeadTimeDays`; lead time is a supplier attribute. |
| D-04 | Med | Supplier (missing `SupplierType`, `StandardLeadTimeDays`) | Source attributes with no column. Lead time is needed by reorder logic (D-03). | Both columns fully populated (6 rows). | Add both columns. | DB-02 | ACCEPTED (decision 2, option A): add `SupplierType`, `StandardLeadTimeDays` to `Supplier`. |
| D-05 | Med | PurchaseOrder.OrderedByEmployeeID | Nullable in the schema and always written as `NULL` by the importer; the source has it on all 262 orders. | 0 nulls in source. | Make it `NOT NULL` and import it. | DB-02 / DATA-02 | PROPOSED: make `OrderedByEmployeeID` mandatory; to confirm. |
| D-06 | Med | Receipt.ReceiptDate | Schema keeps a `DATE`; the source is a `DATETIME`. The matching `RECEIPT` ledger timestamp would no longer equal the receipt time. | 380 of 380 `RECEIPT` rows equal their receipt's timestamp. | Store `ReceiptTimestamp DATETIME`. | DB-02 | ACCEPTED (decision 3, option A): `ReceiptTimestamp` (date and time). |
| D-07 | Low | InventoryBatch.SourceType | INFERRED. Not in the workbook; it is fully determined by whether `Receipt_Item_ID` is null (124 `OPENING`, 380 `RECEIPT`). | Check `ck_batch_source_lineage` already ties the two. | Keep as an explicit, documented, derived label, or drop it and use the null test. | DB-02 | ACCEPTED (decision 6, option C): derived value, computed from `ReceiptItemID`. |
| D-08 | Med | InventoryTransaction.ReceiptItemID | INFERRED and redundant. The source ledger has no such column; the receipt item is reachable through the batch. Two copies can disagree. | Not in the source `Inventory_Transaction` sheet. | Remove it, or enforce equality with `InventoryBatch.ReceiptItemID`. | DB-02 / DB-04 | ACCEPTED (decision 4, option A): remove the column. Backend impact in `BACKEND_IMPACT_NOTES.md`. |
| D-09 | Low | Importer vs source column names | Importer reads `Transaction_Date`, `Receipt_Date`, `Display_Name`, `Lead_Time_Days`, `Source_Type`; the workbook has other names or lacks them. | See `docs/DATA_PROFILE.md`, section 7.2. | Rewrite the mappings after the model decisions. | DATA-02 | DEFERRED to DATA-02 / DATA-03 (importer rewrite). |
| D-10 | Low | TransactionType | INFERRED catalog. The 7 codes match the data; `Direction` (including the unused `EITHER`) and the descriptions are the model's own. | Codes in data: DISPENSE 92,629; RECEIPT 380; OPENING_BALANCE 124; DAMAGE 28; ADJUSTMENT_NEG 18; ADJUSTMENT_POS 14; EXPIRATION 4. | Keep. Document `Direction` as inferred from the dictionary sign rule; remove `EITHER` if unused. | DB-02 | RESOLVED in DB-04: the unused `EITHER` value was removed; `Direction` is `POSITIVE` or `NEGATIVE`. |
| D-11 | Low | Manufacturer | INFERRED entity and surrogate key. | 6 distinct names. | Keep; document as a normalization step. | DB-02 | DOCUMENTED as an inferred normalization step; kept. |
| D-12 | Med | PurchaseOrder.PharmacyID, PharmacyMedication.PharmacyID | INFERRED. The source has no location on `Purchase_Order`; the importer hard-codes `LOC001` in both places. | One location in the source. | Keep, but record the assumption (single site), or derive from the receiving location. | DB-02 | PROPOSED: keep, documented as the single-site assumption; to confirm. |
| D-13 | Low | Receipt (same-timestamp rows) | Two receipts share an identical timestamp; fine for the model, but it means the timestamp is not a usable key. | 294 distinct timestamps for 295 receipts. | None; do not use it as a key. | n/a | No action (timestamp is not used as a key). |
| D-14 | Low | Column widths | Schema columns are equal to or wider than the dictionary (for example ID columns `VARCHAR(10 to 14)` vs 6 to 10, `DECIMAL(12,4)` vs `(10,4)`). | Max observed lengths in `docs/DATA_PROFILE.md`, section 5. | Accept; document as intentional headroom. | DB-04 | DOCUMENTED as intentional headroom. |
| D-15 | Low | Dictionary gaps | Supplier, Pharmacy_Location and Employee are documented only as grouped entries with no per-column type. | Dictionary rows 18, 21, 22. | Define the types in the new data dictionary. | DB-04 | DEFERRED to DB-04 (data dictionary). |
| D-16 | **High** | ReceiptItem | Invariant 3 is not enforced: a receipt item points to a receipt and to a PO line independently, so it can point to a line of a different PO than its receipt. | Data satisfies it (0 violations), the schema does not. | Add a composite key: unique `(POItemID, PurchaseOrderID)` on the line and unique `(ReceiptID, PurchaseOrderID)` on the receipt, then store `PurchaseOrderID` on `ReceiptItem` with two composite FKs. | DB-04 | ACCEPTED (decision 5, option A): composite foreign keys on `ReceiptItem`. |
| D-17 | Med | InventoryBatch redundancy | Supplier, medication, date received and unit cost are controlled redundancy (dictionary), but nothing checks them against the PO chain for received lots. | 0 violations in the data. | Enforce with a trigger or composite FK for `RECEIPT` lots; leave `OPENING` lots free. | DB-04 / DB-06 | RESOLVED in DB-06 (migration `0004`): `sp_check_batch_lineage`, called by triggers on insert and update of a lot, checks the medication, supplier, unit cost and received date of received lots. |
| D-18 | Med | Over-receipt | Nothing stops `SUM(PackagesReceived)` from exceeding `PackagesOrdered` for a line; it is only a post-load smoke check. | 0 over-receipts in the data. | Trigger on `ReceiptItem` insert/update. | DB-04 / DB-06 | RESOLVED in DB-06 (migration `0004`): `sp_check_receipt_line` locks the order line and refuses a receipt beyond the packages ordered, on insert and update. |
| D-19 | Med | InventoryTransaction immutability | The validation trigger runs on `INSERT` only; `UPDATE` and `DELETE` can rewrite the ledger and break the balance. Invariant 4 asks for an audit trail. | Trigger definition. | Add `BEFORE UPDATE` / `BEFORE DELETE` triggers that reject changes. | DB-06 | RESOLVED in DB-06 (migration `0003`): triggers refuse `UPDATE` and `DELETE` on the ledger, including `REPLACE` and `INSERT ... ON DUPLICATE KEY UPDATE`. Mistakes are corrected with an adjustment. |
| D-20 | Med | `RECEIPT` ledger quantity | A `RECEIPT` row's quantity is not tied to `Packages_Received x Package_Size`. | 0 mismatches in the data. | Validate in the receipt routine or a trigger. | DB-06 | RESOLVED in DB-06 (migration `0004`): the movement trigger requires `RECEIPT` = packages x package size, only one per lot, only on received lots; `OPENING_BALANCE` only on opening lots. |
| D-21 | Med | `vw_low_stock` / `vw_inventory_summary` | The source rule is "on hand (non-expired lots) plus valid on-order <= reorder point". The view uses all lots, including expired ones, and ignores on-order. | Dictionary, `Reorder_Point` and `vw_reorder_suggestion`. In the current data no expired lot has stock left. | Rebuild on non-expired balance plus outstanding order units. | DB-06 / DB-07 | RESOLVED. Migration `0006` splits usable and expired stock; migration `0007` adds the valid on-order units to the low-stock comparison (see D-23 for what is valid). |
| D-22 | Med | Views vs dictionary | The dictionary defines `vw_transaction_detail`, `vw_receipt_item_units`, `vw_po_line_status`, `vw_po_status` (per order) and `vw_reorder_suggestion`. The schema has none of the first, second, third and fifth, and its `vw_po_status` is per line, not per order. | Dictionary rows 61 to 66. | Add the missing views and rename the line-level one `vw_po_line_status`. | DB-07 | RESOLVED in DB-07 (migration `0007`): `vw_po_line_status`, per-order `vw_po_status`, `vw_transaction_detail`, `vw_receipt_item_units` and `vw_reorder_suggestion` exist (plus `vw_usage_30d` and `vw_inventory_turnover`). |
| D-23 | Low | `vw_units_on_order` | Counts every unreceived line forever; "valid on-order" is never defined (for example, an old back-ordered line). | 2 lines with no receipt; partial lines in the 2016 shortage scenario. | Define validity (for example, expected date window) and document it. | DB-07 | RESOLVED in DB-07 (migration `0007`): an order line is on order while it has outstanding packages and its expected date is not more than 30 days before the reference time. Older lines are stale back-orders and are ignored. The 30 days is a proposal: it is a constant in the view. In the data, the only outstanding lines are from the last days of the period, so nothing is ignored today. |
| D-24 | Low | ScenarioMetadata.ScenarioDescription | `VARCHAR(255)` vs 300 in the dictionary. | Longest value is 217 characters, so no truncation today. | Widen to 300. | DB-04 | PROPOSED: widen to 300; to confirm (applied in DB-04). |
| D-25 | Low | Batch to PharmacyMedication | A batch can reference a medication that has no `PharmacyMedication` row for its pharmacy. | All 60 medications have a policy row, so today's data is safe. | Optional composite FK; decide with the single-site assumption (D-12). | DB-02 | DOCUMENTED, not enforced (single-site; see `LOGICAL_MODEL.md` §6). |
| D-26 | Low | Scenario descriptions vs data | Three statements of `ScenarioMetadata` descriptions do not match the data: MED050 lot expires 20 Nov, not 30 Nov (V-1); MED028 peaks in October, not September (V-2); the MED033 back-order due date (21 Nov) is not stored (V-3). | `docs/DATA_VALIDATION.md` section 3. | None in the schema; the data wins. Tell the dataset owner. | DATA-04 | DOCUMENTED. Pinned by `tests/db/test_scenarios.py`. |

## 4. Register of inferred fields

Fields and entities that exist in the physical model but not in the workbook. They must stay
marked as inferred in the logical ERD (DB-02) and in the data dictionary (DB-04).

| Item | Derived from | Importer behavior today |
|---|---|---|
| `Manufacturer` table, `ManufacturerID` | distinct `Medication.Manufacturer` | built from the text column |
| `PharmacyMedication` table | `Reorder_Point`, `Target_Days_On_Hand` | filled with `LOC001` |
| `PharmacyMedication.LeadTimeDays` | nothing | would fail (D-03) |
| `PurchaseOrder.PharmacyID` | single site assumption | hard-coded `LOC001` |
| `InventoryBatch.SourceType` | `Receipt_Item_ID IS NULL` | reads a column that does not exist (D-09) |
| `InventoryTransaction.ReceiptItemID` | batch lineage | reads a column that does not exist (D-09) |
| `TransactionType.Direction`, `.Description` | dictionary sign rule | seeded in the DDL |
| `Medication.DisplayName` | `Generic_Name \|\| ' ' \|\| Strength` | reads a column that does not exist (D-09) |

## 5. Decisions taken in DB-02

All six decisions were resolved with the database lead. The resulting model is `docs/LOGICAL_MODEL.md`.

1. **Unit of measure (D-02):** add `InventoryUOM` and `PackageDescription` to `Medication`.
2. **Lead time (D-03, D-04):** it belongs to the supplier; remove it from the stocking policy.
3. **Receipt time (D-06):** store the receipt as a timestamp.
4. **Redundant ledger link (D-08):** remove `ReceiptItemID` from the ledger.
5. **Same purchase order (D-16):** composite foreign keys on `ReceiptItem`.
6. **Lot origin (D-07):** `SourceType` becomes a derived value.

Seven discrepancies are ACCEPTED (D-02, D-03, D-04, D-06, D-07, D-08, D-16). Four were applied as
defaults that are not yet individually confirmed: D-01, D-05, D-12 and D-24. The rest are deferred
or documented, as shown in the Resolution column.

## 6. Acceptance criteria check (DB-01)

- "All 14 source-aligned entities reviewed": section 1 covers the 14 entities and section 2 their 21 relationships, which matched the v0 ERD.
- "Inferred fields flagged": section 4 lists them, and each carries `INFERRED` in sections 1 and 3.
