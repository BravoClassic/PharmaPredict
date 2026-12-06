# Entity-relationship diagram: physical schema v1.0

Source: `db/schema.sql`, which implements the logical model v1.0 (`docs/LOGICAL_MODEL.md`).
14 tables, 20 foreign keys. This is the physical model **as implemented** and verified against a
clean MySQL 8.4 database. The audit that led to these changes is in `docs/ERD_AUDIT.md`, and it was
performed on the previous physical model (v0, 21 relationships).

The diagrams are Mermaid text. They render on GitHub and in the VS Code Markdown preview.

How to read them:

- `PK` primary key, `FK` foreign key, `UK` unique key. A column can carry more than one mark.
- A comment of `inferred` marks something the physical model added that is not in the workbook
  (see `docs/ERD_AUDIT.md`, section 4). `generated` marks a column MySQL computes itself.
- Crow's-foot notation: `||` exactly one, `o|` zero or one, `o{` zero or many.
  Mermaid cannot draw "one or many" where the schema only guarantees "zero or many", so the
  diagrams use the weaker `o{` to match what the database actually enforces.

## Images

Static copies of the two diagrams below, for reports and slides. Use the SVG when you need to zoom;
use the PNG when a tool does not display SVG.

| Diagram | PNG | SVG |
|---|---|---|
| Overview (relationships only) | [erd-physical-overview.png](img/erd-physical-overview.png) | [erd-physical-overview.svg](img/erd-physical-overview.svg) |
| Detailed (all columns) | [erd-physical-detailed.png](img/erd-physical-detailed.png) | [erd-physical-detailed.svg](img/erd-physical-detailed.svg) |

![Physical ERD v1.0, detailed](img/erd-physical-detailed.png)

The images are rendered from the Mermaid blocks in this file. If the schema changes, update the
blocks first and render the images again so the two never disagree.

## 1. Overview (relationships only)

```mermaid
erDiagram
    Manufacturer ||--o{ Medication : "makes"
    Medication ||--o{ PharmacyMedication : "stocking policy"
    Pharmacy ||--o{ PharmacyMedication : "stocking policy"
    Supplier ||--o{ PurchaseOrder : "receives"
    Pharmacy ||--o{ PurchaseOrder : "places"
    Employee ||--o{ PurchaseOrder : "orders"
    PurchaseOrder ||--o{ PurchaseOrderItem : "has lines"
    Medication ||--o{ PurchaseOrderItem : "ordered as"
    PurchaseOrder ||--o{ Receipt : "delivered by"
    Employee ||--o{ Receipt : "receives"
    Receipt ||--o{ ReceiptItem : "has lines"
    PurchaseOrderItem ||--o{ ReceiptItem : "fulfilled by"
    ReceiptItem |o--o| InventoryBatch : "creates lot"
    Medication ||--o{ InventoryBatch : "lots of"
    Supplier ||--o{ InventoryBatch : "supplies"
    Pharmacy ||--o{ InventoryBatch : "holds"
    InventoryBatch ||--o{ InventoryTransaction : "ledger"
    TransactionType ||--o{ InventoryTransaction : "classifies"
    Employee ||--o{ InventoryTransaction : "performs"
    Medication ||--o{ ScenarioMetadata : "test fixture"
```

## 2. Detailed diagram (all columns)

```mermaid
erDiagram
    Manufacturer {
        INT ManufacturerID PK "auto increment; inferred"
        VARCHAR(120) ManufacturerName UK
    }

    Medication {
        VARCHAR(10) MedicationID PK
        VARCHAR(20) NDCNumber UK
        VARCHAR(100) GenericName
        VARCHAR(40) Strength
        VARCHAR(40) DosageForm
        VARCHAR(141) DisplayName "generated, stored"
        INT ManufacturerID FK
        VARCHAR(10) InventoryUOM "CHECK in closed list; unit of stock quantities"
        INT PackageSize "CHECK > 0; units per package"
        VARCHAR(60) PackageDescription
    }

    Pharmacy {
        VARCHAR(10) PharmacyID PK
        VARCHAR(140) PharmacyName
        VARCHAR(60) PharmacyType
        VARCHAR(80) City
        CHAR(2) State
        VARCHAR(10) ZIPCode
    }

    PharmacyMedication {
        VARCHAR(10) PharmacyID PK, FK
        VARCHAR(10) MedicationID PK, FK
        INT ReorderPoint
        INT TargetDaysOnHand "CHECK > 0"
    }

    Supplier {
        VARCHAR(10) SupplierID PK
        VARCHAR(140) SupplierName
        VARCHAR(120) ContactName
        VARCHAR(30) Phone
        VARCHAR(160) Email
        VARCHAR(80) City
        CHAR(2) State
        VARCHAR(30) SupplierType
        INT StandardLeadTimeDays "CHECK > 0"
    }

    Employee {
        VARCHAR(10) EmployeeID PK
        VARCHAR(80) FirstName
        VARCHAR(80) LastName
        VARCHAR(80) Role
    }

    PurchaseOrder {
        VARCHAR(12) PurchaseOrderID PK
        VARCHAR(10) SupplierID FK
        VARCHAR(10) PharmacyID FK "inferred"
        VARCHAR(10) OrderedByEmployeeID FK
        DATE OrderDate
        DATE ExpectedDate "CHECK >= OrderDate"
    }

    PurchaseOrderItem {
        VARCHAR(14) POItemID PK, UK "unique with PurchaseOrderID"
        VARCHAR(12) PurchaseOrderID FK, UK "unique with LineNumber, MedicationID and POItemID"
        INT LineNumber UK "CHECK > 0"
        VARCHAR(10) MedicationID FK, UK
        INT PackagesOrdered "CHECK > 0; packages"
        INT PackageSize "CHECK > 0; snapshot"
        DECIMAL UnitCost "DECIMAL(12,4); CHECK >= 0"
    }

    Receipt {
        VARCHAR(12) ReceiptID PK, UK "unique with PurchaseOrderID"
        VARCHAR(12) PurchaseOrderID FK, UK
        DATETIME ReceiptTimestamp
        VARCHAR(10) ReceivedByEmployeeID FK
    }

    ReceiptItem {
        VARCHAR(14) ReceiptItemID PK
        VARCHAR(12) ReceiptID FK "composite FK with PurchaseOrderID to Receipt"
        VARCHAR(14) POItemID FK "composite FK with PurchaseOrderID to PurchaseOrderItem"
        VARCHAR(12) PurchaseOrderID FK "same order for receipt and line"
        INT PackagesReceived "CHECK > 0; packages"
    }

    InventoryBatch {
        VARCHAR(12) BatchID PK
        VARCHAR(10) MedicationID FK
        VARCHAR(10) SupplierID FK
        VARCHAR(10) PharmacyID FK
        VARCHAR(14) ReceiptItemID FK, UK "null for opening lots"
        VARCHAR(40) LotNumber UK
        DATE DateReceived
        DATE ExpirationDate "CHECK > DateReceived"
        DECIMAL UnitCost "DECIMAL(12,4); CHECK >= 0"
        ENUM SourceType "generated, virtual: OPENING or RECEIPT"
    }

    TransactionType {
        VARCHAR(30) TransactionType PK
        ENUM Direction "POSITIVE or NEGATIVE; inferred"
        VARCHAR(180) Description "inferred"
    }

    InventoryTransaction {
        VARCHAR(14) TransactionID PK
        VARCHAR(12) BatchID FK
        VARCHAR(30) TransactionType FK
        INT QuantityChange "signed; CHECK <> 0"
        DATETIME TransactionTimestamp
        VARCHAR(30) RxNumber "nullable"
        VARCHAR(10) EmployeeID FK
    }

    ScenarioMetadata {
        VARCHAR(10) MedicationID PK, FK
        VARCHAR(60) ScenarioTag PK
        VARCHAR(300) ScenarioDescription
    }

    Manufacturer ||--o{ Medication : "makes"
    Medication ||--o{ PharmacyMedication : "stocking policy"
    Pharmacy ||--o{ PharmacyMedication : "stocking policy"
    Supplier ||--o{ PurchaseOrder : "receives"
    Pharmacy ||--o{ PurchaseOrder : "places"
    Employee ||--o{ PurchaseOrder : "orders"
    PurchaseOrder ||--o{ PurchaseOrderItem : "has lines"
    Medication ||--o{ PurchaseOrderItem : "ordered as"
    PurchaseOrder ||--o{ Receipt : "delivered by"
    Employee ||--o{ Receipt : "receives"
    Receipt ||--o{ ReceiptItem : "has lines"
    PurchaseOrderItem ||--o{ ReceiptItem : "fulfilled by"
    ReceiptItem |o--o| InventoryBatch : "creates lot"
    Medication ||--o{ InventoryBatch : "lots of"
    Supplier ||--o{ InventoryBatch : "supplies"
    Pharmacy ||--o{ InventoryBatch : "holds"
    InventoryBatch ||--o{ InventoryTransaction : "ledger"
    TransactionType ||--o{ InventoryTransaction : "classifies"
    Employee ||--o{ InventoryTransaction : "performs"
    Medication ||--o{ ScenarioMetadata : "test fixture"
```

## 3. What the diagram does not show

**Derived data (views, no stored columns).** On-hand stock is never stored. It is the signed sum of
`InventoryTransaction.QuantityChange` per batch, in the medication's inventory unit.

| View | Purpose |
|---|---|
| `vw_batch_balance` | quantity and value per batch (ledger sum) |
| `vw_inventory_summary` | per pharmacy and medication totals with policy; the balance split into usable and expired stock |
| `vw_reference_clock` | "now" for the historical fixture (latest transaction time) |
| `vw_fefo_eligible` | lots with positive balance that are not expired |
| `vw_fefo_queue` | the FEFO queue: eligible lots with their position, units ahead and running total |
| `vw_expiring_60d` | eligible lots expiring within 60 days |
| `vw_po_line_status` | packages ordered, received and outstanding, per PO line |
| `vw_po_status` | the same per purchase order, with its status (OPEN, PARTIAL, RECEIVED) |
| `vw_units_on_order` | valid on-order units per pharmacy and medication (stale back-orders ignored) |
| `vw_low_stock` | summary rows whose usable stock plus valid on-order units is at or below the reorder point |
| `vw_usage_30d` | units and cost dispensed in the last 30 days |
| `vw_reorder_suggestion` | suggested packages to reach the target days on hand (a proposal, needs approval); also flags usable stock below the reorder point |
| `vw_inventory_turnover` | value, days of supply and annualized turnover per medication |
| `vw_transaction_detail` | each ledger movement valued at its lot cost |
| `vw_receipt_item_units` | each received item in inventory units |

**Generated columns.** `Medication.DisplayName` is `GenericName`, a space and `Strength`, stored.
`InventoryBatch.SourceType` is `OPENING` when `ReceiptItemID` is empty and `RECEIPT` otherwise,
virtual. Neither can be written by hand.

**Composite keys.** `ReceiptItem` carries `PurchaseOrderID` and references `Receipt` by
(`ReceiptID`, `PurchaseOrderID`) and `PurchaseOrderItem` by (`POItemID`, `PurchaseOrderID`). The
database therefore rejects a received item whose order line belongs to a different order than its
receipt (business invariant 3). The targets are the unique keys `uq_receipt_order` and
`uq_poi_item_order`.

**Rules enforced by triggers on `InventoryTransaction`.**

- `trg_inventory_transaction_validate` (before insert): the sign must match the type's direction,
  no dispense on or after expiry, a dispense needs an `RxNumber`, and no movement may take a lot
  balance below zero. It locks the lot first, so movements posted at the same time are checked one
  after the other.
- `trg_inventory_transaction_no_update` and `trg_inventory_transaction_no_delete` (before update and
  before delete): always refuse. The ledger is append-only; a mistake is corrected by posting an
  adjustment. `REPLACE` and `INSERT ... ON DUPLICATE KEY UPDATE` are refused as well.

**FEFO** (migration `0005`). `vw_fefo_queue` ranks the lots that can be dispensed (positive balance, not
expired) by expiration date, then received date, then lot id. `sp_dispense_fefo(pharmacy, medication,
quantity, rx, employee, at)` takes the quantity from those lots in order and posts one `DISPENSE` movement
per lot. It locks the candidate lots in FEFO order, so simultaneous dispenses queue up and cannot deadlock,
and it refuses the whole request, before writing anything, when the usable stock is not enough.

**Receiving rules** (migration `0004`). Triggers on `ReceiptItem` and `InventoryBatch` call two stored
procedures. `sp_check_receipt_line` locks the purchase order line and refuses a receipt beyond the
packages ordered. `sp_check_batch_lineage` refuses a received lot whose medication, supplier, unit
cost or received date differs from its purchase chain (opening lots are exempt). The movement trigger
also requires a `RECEIPT` movement to equal packages received x package size, allows only one per lot,
and allows `OPENING_BALANCE` only on opening lots, once.

**Known gaps** (not drawn because the schema does not enforce them yet; see `docs/ERD_AUDIT.md`):
none from the audit are left open in the ledger and receiving rules (D-17 to D-20 are closed by
migrations `0002` to `0004`). Reporting views (D-21 to D-23) belong to later tasks.
