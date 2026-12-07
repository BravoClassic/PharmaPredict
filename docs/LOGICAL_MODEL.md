# Logical model v1.0 (DB-02)

| | |
|---|---|
| Version | 1.0 |
| Date | 2026-12-05 |
| Status | Approved by the database lead. Review by the backend lead (Dare Akinpelu) pending. |
| Based on | `db/schema.sql` at `107fd91` (physical model v0, see `docs/ERD.md`), the workbook `Hinkle_Pharmacy_Synthetic_Dataset.xlsx`, and the discrepancy log in `docs/ERD_AUDIT.md` |
| Physical counterpart | `docs/ERD.md`: the physical model v1.0, generated from `db/schema.sql` and verified against a clean MySQL 8.4 database. |

This model is implemented in `db/schema.sql` (DB-03). DB-04 adds the remaining integrity rules.

## 1. Changes from the physical model v0

Status: **ACCEPTED** = explicit decision during DB-02. **PROPOSED** = default applied here, to be
confirmed (it was not discussed one by one).

| Audit ID | Change | Status |
|---|---|---|
| D-02 | `Medication` gains `InventoryUOM` and `PackageDescription`. | ACCEPTED |
| D-03 | `PharmacyMedication.LeadTimeDays` is removed. Lead time is a supplier attribute. | ACCEPTED |
| D-04 | `Supplier` gains `SupplierType` and `StandardLeadTimeDays`. | ACCEPTED |
| D-06 | `Receipt.ReceiptDate` (date) becomes `ReceiptTimestamp` (date and time). | ACCEPTED |
| D-08 | `InventoryTransaction.ReceiptItemID` is removed; the link is read through the batch. | ACCEPTED |
| D-16 | `ReceiptItem` gains `PurchaseOrderID`, with composite foreign keys to its receipt and to its purchase order line. | ACCEPTED |
| D-07 | `InventoryBatch.SourceType` becomes a derived value (`OPENING` when there is no receipt item, otherwise `RECEIPT`). | ACCEPTED |
| D-01 | `Medication.DisplayName` becomes derived (`GenericName` followed by `Strength`). | PROPOSED |
| D-05 | `PurchaseOrder.OrderedByEmployeeID` becomes mandatory (the source has it on all 262 orders). | PROPOSED |
| D-12 | `PurchaseOrder.PharmacyID` stays, documented as the single-site assumption. | PROPOSED |

Entities: 14, unchanged. Relationships: 21 in v0, **20** in v1.0 (the redundant link from
`InventoryTransaction` to `ReceiptItem` is gone).

## 2. Diagrams

Static images: [overview PNG](img/erd-logical-overview.png), [overview SVG](img/erd-logical-overview.svg),
[detailed PNG](img/erd-logical-detailed.png), [detailed SVG](img/erd-logical-detailed.svg).

![Logical ERD v1.0, detailed](img/erd-logical-detailed.png)

How to read: `PK` primary key, `FK` foreign key, `UK` unique key. A comment of `derived` means the
value is computed, not stored as an independent fact. `assumed` marks a value the source does not
provide. Types are logical domains (text, integer, decimal, date, datetime, enum); physical sizes
belong to DB-03.

### 2.1 Overview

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

### 2.2 Detailed

```mermaid
erDiagram
    Manufacturer {
        integer ManufacturerID PK "inferred"
        text ManufacturerName UK
    }

    Medication {
        text MedicationID PK
        text NDCNumber UK
        text GenericName
        text DisplayName "derived"
        text Strength
        text DosageForm
        integer ManufacturerID FK
        text InventoryUOM "unit of every stock quantity"
        integer PackageSize "inventory units per package"
        text PackageDescription
    }

    Pharmacy {
        text PharmacyID PK
        text PharmacyName
        text PharmacyType
        text City
        text State
        text ZIPCode
    }

    PharmacyMedication {
        text PharmacyID PK, FK
        text MedicationID PK, FK
        integer ReorderPoint
        integer TargetDaysOnHand
    }

    Supplier {
        text SupplierID PK
        text SupplierName
        text ContactName
        text Phone
        text Email
        text City
        text State
        text SupplierType
        integer StandardLeadTimeDays
    }

    Employee {
        text EmployeeID PK
        text FirstName
        text LastName
        text Role
    }

    PurchaseOrder {
        text PurchaseOrderID PK
        text SupplierID FK
        text PharmacyID FK "assumed"
        text OrderedByEmployeeID FK
        date OrderDate
        date ExpectedDate
    }

    PurchaseOrderItem {
        text POItemID PK
        text PurchaseOrderID FK, UK "unique with LineNumber, with MedicationID and with POItemID"
        integer LineNumber UK
        text MedicationID FK, UK
        integer PackagesOrdered "packages"
        integer PackageSize "snapshot at order time"
        decimal UnitCost "per inventory unit"
    }

    Receipt {
        text ReceiptID PK
        text PurchaseOrderID FK, UK "unique with ReceiptID"
        datetime ReceiptTimestamp
        text ReceivedByEmployeeID FK
    }

    ReceiptItem {
        text ReceiptItemID PK
        text ReceiptID FK "composite FK with PurchaseOrderID to Receipt"
        text POItemID FK "composite FK with PurchaseOrderID to PurchaseOrderItem"
        text PurchaseOrderID FK "same order for receipt and line"
        integer PackagesReceived "packages"
    }

    InventoryBatch {
        text BatchID PK
        text MedicationID FK
        text SupplierID FK
        text PharmacyID FK
        text ReceiptItemID FK, UK "null for opening lots"
        text LotNumber UK
        date DateReceived
        date ExpirationDate
        decimal UnitCost "per inventory unit"
        enum SourceType "derived: OPENING or RECEIPT"
    }

    TransactionType {
        text TransactionType PK
        enum Direction "inferred"
        text Description "inferred"
    }

    InventoryTransaction {
        text TransactionID PK
        text BatchID FK
        text TransactionType FK
        integer QuantityChange "signed, inventory units"
        datetime TransactionTimestamp
        text RxNumber "dispenses only"
        text EmployeeID FK
    }

    ScenarioMetadata {
        text MedicationID PK, FK
        text ScenarioTag PK
        text ScenarioDescription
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

## 3. Lot and ledger invariants

### 3.1 Opening lots

- An **opening lot** is stock that was already on the shelf when the ledger began. In the workbook
  it is a lot with no receipt item: **124 of 504 lots**. Each has exactly one `OPENING_BALANCE`
  ledger row, dated at the opening snapshot (2015-10-19).
- Because opening lots have no purchase chain, `InventoryBatch.ReceiptItemID` is **nullable**. This
  is the only optional link in the receiving chain.
- `InventoryBatch.SourceType` is derived: `OPENING` when `ReceiptItemID` is empty, `RECEIPT`
  otherwise. It cannot disagree with the link because it is computed from it.
- That is why `Supplier`, `Medication` and the dates are kept on the lot itself (controlled
  redundancy): an opening lot has no purchase order to derive them from. For received lots these
  values must equal the purchase chain (the data has 0 violations, and the database now enforces it with triggers, migration `0004`).
- A received lot (`RECEIPT`) maps one-to-one to a receipt item, so `ReceiptItemID` is unique.

### 3.2 Units

Two different units are in play and must never be mixed (business invariant 6).

| Concept | Unit | Where |
|---|---|---|
| Stock quantity, ledger movement | **inventory units** of the drug (`Medication.InventoryUOM`: tablet, capsule, pen, tube, inhaler, nebule or bottle) | `InventoryTransaction.QuantityChange`, balances |
| Purchasing quantity | **packages** | `PurchaseOrderItem.PackagesOrdered`, `ReceiptItem.PackagesReceived` |
| Conversion | `PackageSize` = inventory units per package | units = packages x `PackageSize` |
| Cost | **per inventory unit** | `PurchaseOrderItem.UnitCost`, `InventoryBatch.UnitCost` |

Example from the data: receipt item `RCI000001` received 177 packages of a line whose
`PackageSize` is 5, so the ledger row `TXN0004057` adds **885 units**.

`PurchaseOrderItem.PackageSize` is a **snapshot** of the package size at order time on purpose
(package sizes can change). The conversion for a received item always uses the order line's size,
not the current `Medication.PackageSize`. Today both agree on every line.

### 3.3 Composite keys

| Where | Key | Purpose |
|---|---|---|
| `PharmacyMedication` | primary key (`PharmacyID`, `MedicationID`) | one stocking policy per pharmacy and medication |
| `ScenarioMetadata` | primary key (`MedicationID`, `ScenarioTag`) | a medication can carry several scenario tags |
| `PurchaseOrderItem` | unique (`PurchaseOrderID`, `LineNumber`) | line numbers are unique within an order |
| `PurchaseOrderItem` | unique (`PurchaseOrderID`, `MedicationID`) | a medication appears once per order |
| `PurchaseOrderItem` | unique (`POItemID`, `PurchaseOrderID`) | target of the composite foreign key from `ReceiptItem` |
| `Receipt` | unique (`ReceiptID`, `PurchaseOrderID`) | target of the composite foreign key from `ReceiptItem` |
| `ReceiptItem` | foreign key (`ReceiptID`, `PurchaseOrderID`) to `Receipt` | the item belongs to that receipt |
| `ReceiptItem` | foreign key (`POItemID`, `PurchaseOrderID`) to `PurchaseOrderItem` | the line belongs to the **same** order as the receipt (invariant 3) |

`ReceiptItem.PurchaseOrderID` repeats a fact that follows from its receipt. This is a deliberate,
**controlled redundancy**: the two composite foreign keys make it impossible to store a value that
disagrees with the receipt or the order line. It is the one point where the model departs from strict
third normal form, and it will be justified as such in DOC-01.

### 3.4 Balance semantics

1. **On-hand stock is never stored.** The quantity of a batch is the sum of its signed
   `QuantityChange` values: `QuantityOnHand = SUM(QuantityChange)` for that batch. There is no
   editable stock column anywhere (invariant 1).
2. **Signs follow the transaction type:** `OPENING_BALANCE`, `RECEIPT`, `ADJUSTMENT_POS` are
   positive; `DISPENSE`, `EXPIRATION`, `DAMAGE`, `ADJUSTMENT_NEG` are negative. A movement is never
   zero.
3. **A balance never goes below zero.** A movement that would do so is rejected (invariant 4). In
   the workbook every batch ends at zero or above, and replaying the ledger in time order never dips
   below zero.
4. **Value of a lot** = `QuantityOnHand` x `UnitCost` (cost per inventory unit).
5. **Reconciliation:** the quantity of a received lot's `RECEIPT` row equals
   `PackagesReceived` x the order line's `PackageSize`.
6. **Expired stock stays in the balance until it is written off.** Expiry does not change a lot's
   balance; an `EXPIRATION` transaction does. In the data, all 52 lots that had expired by the end
   of the period have a balance of zero (consumed or written off with 4 `EXPIRATION` rows). Because
   expired stock cannot be dispensed, `vw_inventory_summary` splits each balance into
   `UsableQuantity` and `ExpiredQuantity`, and the low-stock list compares the usable part (migration `0006`). Units on order count too, but only
   valid ones: outstanding units on lines whose expected date is not more than 30 days before the
   reference time (migration `0007`).
7. **FEFO eligibility** is a rule over balances, not a stored state: a lot is eligible when its
   balance is positive and it has not expired as of the reference time (invariant 5). Eligible lots
   are ranked first-expired-first-out in `vw_fefo_queue`, and `sp_dispense_fefo` dispenses along that
   order (migration `0005`).
8. **Reference time.** The fixture is historical (2015-10-19 to 2016-11-07). "Now" for demos and
   tests is the latest transaction timestamp in the ledger; a production deployment would use the
   wall clock.

## 4. Business invariants and how the model covers them

| # | Invariant | Where it lives in the model | Enforced today | To be enforced in |
|---|---|---|---|---|
| 1 | Lot balance = signed sum of ledger movements | no stock column; balance derived | yes (by design) | n/a |
| 2 | Opening lots may lack a receipt link | `InventoryBatch.ReceiptItemID` nullable; `SourceType` derived | yes | n/a |
| 3 | PO items belong to a PO; received items match PO lines | composite foreign keys on `ReceiptItem`; receiving triggers (no over-receipt, lot matches its purchase chain, one `RECEIPT` of packages x package size per lot) | yes (tested) | n/a |
| 4 | Stock movements are atomic, reject negatives, leave an audit trail | ledger is append-only | negatives: yes (trigger; also when several people post at once, because it locks the lot). Atomicity: partial. Audit: yes, the ledger is append-only (migration `0003`) | BE-05 (atomic postings) |
| 5 | FEFO excludes expired and empty lots | rule over balances and the reference time | yes (view) | DB-06 |
| 6 | Package units are not mixed with inventory units | `InventoryUOM`, `PackageSize`, packages vs units columns | columns exist; no database rule checks the conversion yet | DB-04 |
| 7 | System-suggested purchases or adjustments need explicit human approval | not a database concern in this version; application rule | no | BE-10 |
| 8 | Scenario metadata is synthetic test data, not stock | `ScenarioMetadata` has no link to balances | yes | n/a |

## 5. Inferred fields and assumptions

Elements in the model that the workbook does not provide (see `docs/ERD_AUDIT.md`, section 4):

- `Manufacturer` table and key, derived from the text column `Medication.Manufacturer`.
- `PharmacyMedication` table, splitting the per-site policy out of `Medication`.
- `TransactionType.Direction` and `Description`.
- `PurchaseOrder.PharmacyID`, `PharmacyMedication.PharmacyID`: **single-site assumption**
  (the workbook has one location, `LOC001`, and the purchase order sheet has no location column).
- `ReceiptItem.PurchaseOrderID`: derived from the receipt, kept by design (section 3.3).
- `Medication.DisplayName` and `InventoryBatch.SourceType`: derived values.

## 6. Items still open

- Confirm the three PROPOSED changes in section 1 (D-01, D-05, D-12).
- D-25: a lot could reference a medication with no policy row for its pharmacy. Not enforced; safe
  while there is one pharmacy and every medication has a policy row. Revisit if multi-site is added.
- Deferred to later tasks, as listed in the Resolution column of `docs/ERD_AUDIT.md`: ledger
  immutability, over-receipt, lineage checks, reporting views and the importer rewrite.
- The backend lead (Dare Akinpelu) must review the effect on backend code (`docs/BACKEND_IMPACT_NOTES.md`).
