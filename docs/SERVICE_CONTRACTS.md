# Backend service contracts

This document is the implementation contract for the PharmaPredict application layer.

## Inventory reads

### inventory_summary(pharmacy_id)
Returns medication-level on-hand quantity, valuation, reorder point and earliest active expiration.

### fefo_batches(pharmacy_id, medication_id)
Returns only positive, unexpired batches ordered by earliest expiration.

### transaction_history(pharmacy_id, medication_id, limit)
Returns signed movements newest-first.

## Inventory writes

All writes run inside one SQLAlchemy transaction. Database constraints/triggers are the final safety boundary.

### dispense(...)
- quantity must be positive
- Rx number is required
- allocate only from FEFO-eligible batches
- lock each batch before posting
- never create a negative balance
- split one dispense across batches when needed

### adjust(...)
- quantity delta cannot be zero
- negative adjustments cannot reduce the batch below zero
- employee and batch are required
- creates one signed ADJUSTMENT_POS/ADJUSTMENT_NEG movement

### receive_purchase_order(...)
- receipt must reference an existing purchase order
- each receipt line must reference a PO item on that order
- cumulative packages received cannot exceed packages ordered
- one ReceiptItem creates one InventoryBatch in this project fixture
- receipt + receipt items + batches + positive RECEIPT ledger movements are atomic

## Purchasing

### create_purchase_order(...)
- supplier, pharmacy and ordering employee must exist
- order contains one or more medication lines
- package quantity and unit cost must be positive/nonnegative
- package size is snapshotted from Medication when the order is created

### outstanding_po_lines(...)
Returns ordered, received and outstanding package quantities.

## Analytics

### reorder_recommendations(pharmacy_id)
Uses:
- usable on-hand stock
- 30-day dispense usage
- pharmacy-specific target days on hand
- units already outstanding on purchase orders
- package size

Suggested units = max(target stock - on hand - on order, 0), rounded up to a purchasable package.

### valuation_report(pharmacy_id)
Uses remaining batch units × historical batch acquisition cost.

### activity_report(pharmacy_id, days)
Aggregates signed movements by transaction type.

## Advisory layer

Advisories are read-only. They may recommend:
- LOW_STOCK
- EXPIRING_SOON
- FEFO_PRIORITY
- OVERSTOCK_REVIEW

They never insert inventory transactions, create purchase orders, receive stock or approve adjustments. High-impact actions require explicit human authorization.
