# Entity-relationship diagram: current physical schema

Source: `db/schema.sql` at commit `107fd91` (14 tables). This is the model **as implemented today**,
before the changes proposed in `docs/ERD_AUDIT.md`. The versioned logical ERD, `docs/LOGICAL_MODEL.md` (DB-02), is the reference model from now on; this file keeps describing what `schema.sql` contains until DB-03 applies it.

The diagrams are Mermaid text. They render on GitHub and in the VS Code Markdown preview.

How to read them:

- `PK` primary key, `FK` foreign key, `UK` unique key.
- A comment of `inferred` marks something the physical model added that is not in the workbook
  (see section 4 of `docs/ERD_AUDIT.md`).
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

![Physical ERD, detailed](img/erd-physical-detailed.png)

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
    Employee |o--o{ PurchaseOrder : "orders"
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
    ReceiptItem |o--o{ InventoryTransaction : "inferred link"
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
        VARCHAR(140) DisplayName "derived in source"
        VARCHAR(40) Strength
        VARCHAR(40) DosageForm
        INT ManufacturerID FK
        INT PackageSize "CHECK > 0"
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
        INT LeadTimeDays "CHECK > 0; no source"
    }

    Supplier {
        VARCHAR(10) SupplierID PK
        VARCHAR(140) SupplierName
        VARCHAR(120) ContactName
        VARCHAR(30) Phone
        VARCHAR(160) Email
        VARCHAR(80) City
        CHAR(2) State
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
        VARCHAR(10) OrderedByEmployeeID FK "nullable"
        DATE OrderDate
        DATE ExpectedDate "CHECK >= OrderDate"
    }

    PurchaseOrderItem {
        VARCHAR(14) POItemID PK
        VARCHAR(12) PurchaseOrderID FK, UK "unique with LineNumber; unique with MedicationID"
        INT LineNumber UK
        VARCHAR(10) MedicationID FK, UK
        INT PackagesOrdered "CHECK > 0"
        INT PackageSize "CHECK > 0; snapshot"
        DECIMAL UnitCost "DECIMAL(12,4); CHECK >= 0"
    }

    Receipt {
        VARCHAR(12) ReceiptID PK
        VARCHAR(12) PurchaseOrderID FK
        DATE ReceiptDate "source is a timestamp"
        VARCHAR(10) ReceivedByEmployeeID FK
    }

    ReceiptItem {
        VARCHAR(14) ReceiptItemID PK
        VARCHAR(12) ReceiptID FK
        VARCHAR(14) POItemID FK
        INT PackagesReceived "CHECK > 0"
    }

    InventoryBatch {
        VARCHAR(12) BatchID PK
        VARCHAR(10) MedicationID FK
        VARCHAR(10) SupplierID FK
        VARCHAR(10) PharmacyID FK
        VARCHAR(14) ReceiptItemID FK, UK "nullable; null = opening lot"
        VARCHAR(40) LotNumber UK
        DATE DateReceived
        DATE ExpirationDate "CHECK > DateReceived"
        DECIMAL UnitCost "DECIMAL(12,4); CHECK >= 0"
        ENUM SourceType "OPENING or RECEIPT; inferred"
    }

    TransactionType {
        VARCHAR(30) TransactionType PK
        ENUM Direction "POSITIVE, NEGATIVE, EITHER; inferred"
        VARCHAR(180) Description "inferred"
    }

    InventoryTransaction {
        VARCHAR(14) TransactionID PK
        VARCHAR(12) BatchID FK
        VARCHAR(30) TransactionType FK
        INT QuantityChange "signed; CHECK <> 0"
        DATETIME TransactionTimestamp
        VARCHAR(14) ReceiptItemID FK "nullable; inferred"
        VARCHAR(30) RxNumber "nullable"
        VARCHAR(10) EmployeeID FK
    }

    ScenarioMetadata {
        VARCHAR(10) MedicationID PK, FK
        VARCHAR(60) ScenarioTag PK
        VARCHAR(255) ScenarioDescription
    }

    Manufacturer ||--o{ Medication : "makes"
    Medication ||--o{ PharmacyMedication : "stocking policy"
    Pharmacy ||--o{ PharmacyMedication : "stocking policy"
    Supplier ||--o{ PurchaseOrder : "receives"
    Pharmacy ||--o{ PurchaseOrder : "places"
    Employee |o--o{ PurchaseOrder : "orders"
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
    ReceiptItem |o--o{ InventoryTransaction : "inferred link"
    Employee ||--o{ InventoryTransaction : "performs"
    Medication ||--o{ ScenarioMetadata : "test fixture"
```

## 3. What the diagram does not show

**Derived data (views, no stored columns).** On-hand stock is never stored. It is the signed sum of
`InventoryTransaction.QuantityChange` per batch.

| View | Purpose |
|---|---|
| `vw_batch_balance` | quantity and value per batch (ledger sum) |
| `vw_inventory_summary` | per pharmacy and medication totals with policy |
| `vw_reference_clock` | "now" for the historical fixture (latest transaction time) |
| `vw_fefo_eligible` | lots with positive balance that are not expired |
| `vw_expiring_60d` | eligible lots expiring within 60 days |
| `vw_po_status` | received vs ordered, per PO line |
| `vw_units_on_order` | outstanding units per pharmacy and medication |
| `vw_low_stock` | summary rows at or below the reorder point |

**Rules enforced by trigger `trg_inventory_transaction_validate` (before insert on `InventoryTransaction`).**
Sign must match the type's direction, no dispense on or after expiry, a dispense needs an
`RxNumber`, and no movement may take a batch balance below zero.

**Constraints on lineage.** `ck_batch_source_lineage` requires `SourceType = 'OPENING'` with a null
`ReceiptItemID`, or `SourceType = 'RECEIPT'` with a non-null one. This is how opening lots avoid a
receipt link (business invariant 2).

**Known gaps** (not drawn because the schema does not enforce them): the receipt item and its
receipt must belong to the same purchase order, over-receipt is only checked after loading, and
the ledger can still be changed by `UPDATE` or `DELETE`. See `docs/ERD_AUDIT.md`, items D-16, D-18 and D-19.
