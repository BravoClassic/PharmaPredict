# SQL evidence for the core database requirements (DOC-02)

Collected from database `pharmapredict` on MySQL 8.4.13 with 93,197 ledger movements, by `python scripts/sql_evidence.py`. Demonstrations that must be refused run inside a transaction that is rolled back. Results show at most eight rows.

| Item | Requirement | Result |
|---|---|---|
| R1 | The balance of a lot is the sum of its signed movements | 504 row(s) |
| R1b | No stored stock column, and the view agrees with the ledger for every lot | 1 row(s) |
| R2 | Opening lots have no receipt link | 2 row(s) |
| R3 | A received line must match an order line of the same order | all refused |
| R4 | A movement that would make a balance negative is refused | all refused |
| R4b | Every movement records who, what and when | 93197 row(s) |
| R4c | The ledger cannot be edited or deleted | all refused |
| R5 | FEFO queue: expired lots and lots without stock are excluded | 3 row(s) |
| R5b | No lot in the queue is expired or empty | 1 row(s) |
| R5c | Atomic FEFO dispense across two lots | 2 row(s) |
| R6 | Package units are never mixed with inventory units | 380 row(s) |
| R7 | System suggestions are proposals only | 3 row(s) |
| R8 | Scenario metadata are not operating stock | 1 row(s) |
| R9 | Invalid values are refused by constraints | all refused |
| R10 | Inventory valuation | 60 row(s) |
| R10b | Total inventory value | 1 row(s) |
| R11 | Purchase order status | 3 row(s) |
| R12 | Expiring lots | 1 row(s) |
| R13 | Turnover and days of supply | 60 row(s) |

## R1. The balance of a lot is the sum of its signed movements

**Requirement.** R1. Stock on hand is derived from the ledger. No editable stock column exists.

**How the database guarantees it.** InventoryTransaction stores signed quantities; vw_batch_balance adds them up. No other table has a stock quantity column.

**Tests.** tests/db/test_stock_rules.py; tests/db/test_importer.py (balance reconciliation)

```sql
SELECT b.LotNumber, b.QuantityOnHand AS view_balance,
       (SELECT SUM(t.QuantityChange) FROM InventoryTransaction t WHERE t.BatchID = b.BatchID) AS ledger_sum
FROM vw_batch_balance b
ORDER BY b.QuantityOnHand DESC
```

*The two columns are equal for every lot (checked below).*

| LotNumber | view_balance | ledger_sum |
|---|---|---|
| LOT1241214 | 55,000 | 55,000 |
| LOT5712558 | 34,640 | 34,640 |
| LOT1847357 | 29,000 | 29,000 |
| LOT8515269 | 28,557 | 28,557 |
| LOT9183848 | 21,140 | 21,140 |

*499 more row(s) not shown.*

## R1b. No stored stock column, and the view agrees with the ledger for every lot

**Requirement.** R1. (continued)

**How the database guarantees it.** The only quantity columns outside the ledger count packages or policy values; the check below compares all 504 lots.

**Tests.** tests/db/test_importer.py

```sql
SELECT
  (SELECT COUNT(*) FROM vw_batch_balance) AS lots,
  (SELECT COUNT(*) FROM vw_batch_balance b
    WHERE b.QuantityOnHand <> COALESCE((SELECT SUM(t.QuantityChange) FROM InventoryTransaction t WHERE t.BatchID = b.BatchID), 0)) AS lots_that_disagree,
  (SELECT COALESCE(GROUP_CONCAT(CONCAT(c.table_name, '.', c.column_name) SEPARATOR ', '), '(none)')
     FROM information_schema.columns c JOIN information_schema.tables t
       ON t.table_schema = c.table_schema AND t.table_name = c.table_name AND t.table_type = 'BASE TABLE'
    WHERE c.table_schema = DATABASE() AND c.column_name REGEXP 'QuantityOnHand|Stock|Balance') AS stored_stock_columns
```

| lots | lots_that_disagree | stored_stock_columns |
|---|---|---|
| 504 | 0 | (none) |

## R2. Opening lots have no receipt link

**Requirement.** R2. Opening-inventory lots may have no purchase receipt, so that link is optional.

**How the database guarantees it.** InventoryBatch.ReceiptItemID is nullable and unique. SourceType is derived from it.

**Tests.** tests/db/test_unique_keys.py; tests/db/test_scenarios.py

```sql
SELECT SourceType, COUNT(*) AS lots, SUM(ReceiptItemID IS NULL) AS without_receipt_item
FROM InventoryBatch GROUP BY SourceType ORDER BY SourceType
```

| SourceType | lots | without_receipt_item |
|---|---|---|
| OPENING | 124 | 124 |
| RECEIPT | 380 | 0 |

## R3. A received line must match an order line of the same order

**Requirement.** R3. Every order line belongs to one order, and a received item must reference a matching line.

**How the database guarantees it.** Composite foreign keys tie ReceiptItem to its receipt and to its order line through the same PurchaseOrderID; a trigger refuses receiving more than was ordered.

**Tests.** tests/db/test_composite_keys.py; tests/db/test_receiving_rules.py

```sql
INSERT INTO ReceiptItem (ReceiptItemID, ReceiptID, POItemID, PurchaseOrderID, PackagesReceived)
VALUES ('RCIDEMO1', 'RCV00001', 'POI000361', 'PO00001', 1)  -- open line of a different order, so only the composite key can refuse it

INSERT INTO ReceiptItem (ReceiptItemID, ReceiptID, POItemID, PurchaseOrderID, PackagesReceived)
VALUES ('RCIDEMO2', 'RCV00001', 'POI000001', 'PO00001', 1)  -- line that is already fully received
```

| Statement | Result |
|---|---|
| INSERT INTO ReceiptItem (ReceiptItemID, ReceiptID, POItemID, PurchaseO | Error 1452: Cannot add or update a child row: a foreign key constraint fails (`pharmapredict`.`ReceiptItem`, CONSTRAINT `fk_ri_po_item` FOREIGN KEY (`POItemID`, `PurchaseOrderID`) REFERENCES `PurchaseOrderItem` (`POItemID`, `PurchaseOrderID`)) |
| INSERT INTO ReceiptItem (ReceiptItemID, ReceiptID, POItemID, PurchaseO | Error 1644: Received packages would exceed the packages ordered for the purchase order line |

## R4. A movement that would make a balance negative is refused

**Requirement.** R4. Stock movements are atomic, reject negative balances and leave an audit trail.

**How the database guarantees it.** The movement trigger locks the lot and checks the new balance before the row is written; the statement fails as a whole.

**Tests.** tests/db/test_stock_rules.py; tests/db/test_movement_safety.py

```sql
INSERT INTO InventoryTransaction (TransactionID, BatchID, TransactionType, QuantityChange, TransactionTimestamp, RxNumber, EmployeeID)
VALUES ('TXDEMO0001', 'BAT00471', 'DISPENSE', -55001, '2016-11-07 20:55:35', 'RXDEMO', 'EMP001')  -- one unit more than the lot holds
```

*The attempt runs in a transaction that is rolled back, so the ledger is unchanged.*

| Statement | Result |
|---|---|
| INSERT INTO InventoryTransaction (TransactionID, BatchID, TransactionT | Error 1644: Inventory movement would create a negative batch balance |

## R4b. Every movement records who, what and when

**Requirement.** R4. (continued)

**How the database guarantees it.** Each ledger row carries its type, signed quantity, timestamp and employee, and rows cannot be edited.

**Tests.** tests/db/test_ledger_immutability.py

```sql
SELECT t.TransactionID, t.TransactionType, t.QuantityChange, t.TransactionTimestamp, t.EmployeeID
FROM InventoryTransaction t
ORDER BY t.TransactionTimestamp DESC, t.TransactionID DESC
```

| TransactionID | TransactionType | QuantityChange | TransactionTimestamp | EmployeeID |
|---|---|---|---|---|
| TXN0093197 | DISPENSE | -30 | 2016-11-07 20:55:35 | EMP001 |
| TXN0093196 | DISPENSE | -30 | 2016-11-07 20:53:36 | EMP004 |
| TXN0093195 | DISPENSE | -90 | 2016-11-07 20:53:33 | EMP004 |
| TXN0093194 | DISPENSE | -5 | 2016-11-07 20:50:56 | EMP001 |
| TXN0093193 | DISPENSE | -14 | 2016-11-07 20:50:45 | EMP005 |

*93192 more row(s) not shown.*

## R4c. The ledger cannot be edited or deleted

**Requirement.** R4. (continued)

**How the database guarantees it.** Triggers refuse any UPDATE or DELETE of a ledger row. A mistake is corrected by posting an adjustment.

**Tests.** tests/db/test_ledger_immutability.py

```sql
UPDATE InventoryTransaction SET QuantityChange = QuantityChange WHERE TransactionID = 'TXN0000001'

DELETE FROM InventoryTransaction WHERE TransactionID = 'TXN0000001'
```

| Statement | Result |
|---|---|
| UPDATE InventoryTransaction SET QuantityChange = QuantityChange WHERE  | Error 1644: The ledger is append-only: a movement cannot be changed. Post a correcting adjustment instead |
| DELETE FROM InventoryTransaction WHERE TransactionID = 'TXN0000001' | Error 1644: The ledger is append-only: a movement cannot be deleted. Post a correcting adjustment instead |

## R5. FEFO queue: expired lots and lots without stock are excluded

**Requirement.** R5. First-expired, first-out dispensing excludes expired lots and lots without positive balance.

**How the database guarantees it.** vw_fefo_queue ranks only eligible lots by expiration date, then received date, then lot.

**Tests.** tests/db/test_fefo.py; tests/db/test_usable_stock.py

```sql
SELECT MedicationID, LotNumber, ExpirationDate, QuantityOnHand, FefoRank, CumulativeQuantity
FROM vw_fefo_queue
WHERE MedicationID = (SELECT MedicationID FROM vw_fefo_queue GROUP BY MedicationID ORDER BY COUNT(*) DESC, MedicationID LIMIT 1)
ORDER BY FefoRank
```

| MedicationID | LotNumber | ExpirationDate | QuantityOnHand | FefoRank | CumulativeQuantity |
|---|---|---|---|---|---|
| MED008 | LOT1847357 | 2018-04-16 | 29,000 | 1 | 29,000 |
| MED008 | LOT8717211 | 2018-06-08 | 2,232 | 2 | 31,232 |
| MED008 | LOT1241214 | 2018-09-06 | 55,000 | 3 | 86,232 |

## R5b. No lot in the queue is expired or empty

**Requirement.** R5. (continued)

**How the database guarantees it.** The queue is built from the same rule as the usable-stock figures.

**Tests.** tests/db/test_fefo.py

```sql
SELECT (SELECT COUNT(*) FROM vw_fefo_queue) AS lots_in_queue,
       (SELECT COUNT(*) FROM vw_fefo_queue q CROSS JOIN vw_reference_clock c
         WHERE q.QuantityOnHand <= 0 OR q.ExpirationDate <= DATE(c.AsOfTimestamp)) AS expired_or_empty_in_queue
```

| lots_in_queue | expired_or_empty_in_queue |
|---|---|
| 108 | 0 |

## R5c. Atomic FEFO dispense across two lots

**Requirement.** R5. (continued)

**How the database guarantees it.** sp_dispense_fefo takes the stock from the lots in queue order and posts one movement per lot, all or nothing.

**Tests.** tests/db/test_fefo.py

```sql
CALL sp_dispense_fefo('LOC001', 'MED002', 18575, 'RXDEMO', 'EMP001', NULL);
```

*The request is five units larger than the first lot, so the procedure takes from two lots. The transaction is rolled back afterwards.*

| FefoRank | TransactionID | BatchID | LotNumber | ExpirationDate | QuantityDispensed |
|---|---|---|---|---|---|
| 1 | TXFA5E24AB9D53 | BAT00472 | LOT9639399 | 2018-06-10 | 18570 |
| 2 | TX22C3A70F7D6B | BAT00405 | LOT5489795 | 2019-01-14 | 5 |

## R6. Package units are never mixed with inventory units

**Requirement.** R6. Orders and receipts count packages; the ledger counts inventory units.

**How the database guarantees it.** PackageSize on each order line converts packages to units; the RECEIPT movement must equal packages times that size.

**Tests.** tests/db/test_receiving_rules.py

```sql
SELECT u.ReceiptItemID, u.PackagesReceived, u.PackageSize, u.UnitsReceived,
       (SELECT t.QuantityChange FROM InventoryBatch b JOIN InventoryTransaction t ON t.BatchID = b.BatchID AND t.TransactionType = 'RECEIPT'
         WHERE b.ReceiptItemID = u.ReceiptItemID) AS receipt_movement
FROM vw_receipt_item_units u ORDER BY u.ReceiptItemID
```

| ReceiptItemID | PackagesReceived | PackageSize | UnitsReceived | receipt_movement |
|---|---|---|---|---|
| RCI000001 | 177 | 5 | 885 | 885 |
| RCI000002 | 298 | 60 | 17880 | 17880 |
| RCI000003 | 88 | 5 | 440 | 440 |
| RCI000004 | 81 | 90 | 7290 | 7290 |
| RCI000005 | 96 | 4 | 384 | 384 |

*375 more row(s) not shown.*

## R7. System suggestions are proposals only

**Requirement.** R7. Purchases and adjustments suggested by the system require explicit human approval.

**How the database guarantees it.** vw_reorder_suggestion only reads data and proposes packages. Approval is enforced by the application layer in Phase III; the database cannot enforce it alone.

**Tests.** tests/db/test_reporting_views.py

```sql
SELECT MedicationID, DisplayName, UsableQuantity, UnitsOnOrder, ReorderPoint, BelowReorderPoint, NeedsReorder, SuggestedPackages
FROM vw_reorder_suggestion WHERE BelowReorderPoint = 1 ORDER BY MedicationID
```

*The three medications below their reorder point already have an order in flight, so no new purchase is suggested.*

| MedicationID | DisplayName | UsableQuantity | UnitsOnOrder | ReorderPoint | BelowReorderPoint | NeedsReorder | SuggestedPackages |
|---|---|---|---|---|---|---|---|
| MED012 | Azithromycin 250 mg | 144 | 1,800 | 150 | 1 | 0 | 0 |
| MED033 | Liraglutide 18 mg/3 mL | 111 | 138 | 148 | 1 | 0 | 0 |
| MED040 | Clonidine 0.1 mg | 630 | 13,100 | 1210 | 1 | 0 | 0 |

## R8. Scenario metadata are not operating stock

**Requirement.** R8. Scenario metadata are synthetic test fixtures.

**How the database guarantees it.** No stock, valuation or reorder view reads ScenarioMetadata.

**Tests.** tests/db/test_scenarios.py

```sql
SELECT COUNT(*) AS views_that_read_ScenarioMetadata,
       (SELECT COUNT(*) FROM ScenarioMetadata) AS scenario_rows
FROM information_schema.views
WHERE table_schema = DATABASE() AND view_definition LIKE '%ScenarioMetadata%'
```

| views_that_read_ScenarioMetadata | scenario_rows |
|---|---|
| 0 | 8 |

## R9. Invalid values are refused by constraints

**Requirement.** Integrity. Keys, uniqueness and value rules reject invalid data.

**How the database guarantees it.** PRIMARY KEY, UNIQUE, FOREIGN KEY and CHECK constraints.

**Tests.** tests/db/test_primary_keys.py; test_unique_keys.py; test_foreign_keys.py; test_check_constraints.py

```sql
UPDATE PurchaseOrderItem SET UnitCost = -1 WHERE POItemID = 'POI000001'  -- CHECK: cost not negative

UPDATE PurchaseOrderItem SET PackagesOrdered = 0 WHERE POItemID = 'POI000001'  -- CHECK: at least one package

INSERT INTO Medication (MedicationID, NDCNumber, GenericName, Strength, DosageForm, ManufacturerID, InventoryUOM, PackageSize, PackageDescription) SELECT 'MEDDEMO', NDCNumber, 'x', 'x', 'x', ManufacturerID, InventoryUOM, PackageSize, 'x' FROM Medication LIMIT 1  -- UNIQUE: repeated NDC

INSERT INTO PurchaseOrder (PurchaseOrderID, SupplierID, PharmacyID, OrderedByEmployeeID, OrderDate) VALUES ('PODEMO', 'NOSUCH', 'LOC001', 'EMP001', '2016-01-01')  -- FOREIGN KEY
```

| Statement | Result |
|---|---|
| UPDATE PurchaseOrderItem SET UnitCost = -1 WHERE POItemID = 'POI000001 | Error 3819: Check constraint 'ck_poi_unit_cost' is violated. |
| UPDATE PurchaseOrderItem SET PackagesOrdered = 0 WHERE POItemID = 'POI | Error 3819: Check constraint 'ck_poi_packages' is violated. |
| INSERT INTO Medication (MedicationID, NDCNumber, GenericName, Strength | Error 1062: Duplicate entry 'SYN-00001' for key 'Medication.uq_medication_ndc' |
| INSERT INTO PurchaseOrder (PurchaseOrderID, SupplierID, PharmacyID, Or | Error 1452: Cannot add or update a child row: a foreign key constraint fails (`pharmapredict`.`PurchaseOrder`, CONSTRAINT `fk_po_supplier` FOREIGN KEY (`SupplierID`) REFERENCES `Supplier` (`SupplierID`)) |

## R10. Inventory valuation

**Requirement.** Reporting. Inventory value by medication and in total.

**How the database guarantees it.** Value is quantity on hand times the unit cost of each lot, summed per medication.

**Tests.** tests/db/test_reporting_views.py

```sql
SELECT MedicationID, DisplayName, QuantityOnHand, UsableQuantity, InventoryValue
FROM vw_inventory_summary ORDER BY InventoryValue DESC
```

| MedicationID | DisplayName | QuantityOnHand | UsableQuantity | InventoryValue |
|---|---|---|---|---|
| MED030 | Insulin Glargine 100 units/mL (3 mL pen) | 1,255 | 1,255 | 98,075.0735 |
| MED034 | Apixaban 5 mg | 16,952 | 16,952 | 97,977.4744 |
| MED032 | Dulaglutide 1.5 mg/0.5 mL | 474 | 474 | 83,008.7682 |
| MED031 | Insulin Lispro 100 units/mL (3 mL pen) | 518 | 518 | 55,187.5646 |
| MED035 | Rivaroxaban 20 mg | 3,930 | 3,930 | 52,638.42 |

*55 more row(s) not shown.*

## R10b. Total inventory value

**Requirement.** Reporting. (continued)

**How the database guarantees it.** Adds the value of every lot.

**Tests.** tests/db/test_reporting_views.py

```sql
SELECT COUNT(*) AS medications, SUM(InventoryValue) AS total_inventory_value FROM vw_inventory_summary
```

| medications | total_inventory_value |
|---|---|
| 60 | 504,943.6995 |

## R11. Purchase order status

**Requirement.** Reporting. Status of every order from its receipts.

**How the database guarantees it.** OPEN when nothing was received, PARTIAL while packages are outstanding, RECEIVED when everything arrived.

**Tests.** tests/db/test_reporting_views.py

```sql
SELECT POStatus, COUNT(*) AS orders, SUM(PackagesOutstanding) AS packages_outstanding FROM vw_po_status GROUP BY POStatus ORDER BY POStatus
```

| POStatus | orders | packages_outstanding |
|---|---|---|
| OPEN | 1 | 191 |
| PARTIAL | 1 | 46 |
| RECEIVED | 260 | 0 |

## R12. Expiring lots

**Requirement.** Reporting. Lots that expire within 60 days of the reference time.

**How the database guarantees it.** vw_expiring_60d lists eligible lots near expiration.

**Tests.** tests/db/test_fefo.py

```sql
SELECT MedicationID, LotNumber, ExpirationDate, QuantityOnHand FROM vw_expiring_60d ORDER BY ExpirationDate
```

| MedicationID | LotNumber | ExpirationDate | QuantityOnHand |
|---|---|---|---|
| MED050 | LOT1609440 | 2016-11-20 | 2,190 |

## R13. Turnover and days of supply

**Requirement.** Reporting. How fast each medication moves.

**How the database guarantees it.** Cost dispensed in 30 days, annualized, over the current inventory value; usable units over average daily use.

**Tests.** tests/db/test_reporting_views.py

```sql
SELECT MedicationID, DisplayName, UnitsDispensed30d, ROUND(DaysOfSupply, 1) AS days_of_supply, ROUND(AnnualizedTurnover, 1) AS annualized_turnover
FROM vw_inventory_turnover WHERE AnnualizedTurnover IS NOT NULL ORDER BY AnnualizedTurnover DESC
```

| MedicationID | DisplayName | UnitsDispensed30d | days_of_supply | annualized_turnover |
|---|---|---|---|---|
| MED040 | Clonidine 0.1 mg | 6,840 | 2.8 | 131.9 |
| MED012 | Azithromycin 250 mg | 960 | 4.5 | 81.1 |
| MED043 | Allopurinol 300 mg | 3,930 | 6.3 | 57.5 |
| MED039 | Warfarin 5 mg | 3,150 | 10.2 | 35.7 |
| MED042 | Finasteride 5 mg | 3,360 | 12.7 | 28.9 |

*55 more row(s) not shown.*

## Screenshots

The results above are text captures of the SQL client. Screenshots of the application forms and reports belong to the interface track (UI-13) and the final presentation.

