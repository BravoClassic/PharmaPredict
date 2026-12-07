"""Purchase-order and receiving services aligned to logical model v1.0."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session


def _id(prefix: str, hex_chars: int) -> str:
    return prefix + uuid4().hex[:hex_chars].upper()


@dataclass(frozen=True)
class PurchaseOrderLineInput:
    medication_id: str
    packages_ordered: int
    unit_cost: Decimal


@dataclass(frozen=True)
class ReceiptLineInput:
    po_item_id: str
    packages_received: int
    lot_number: str
    expiration_date: date


@dataclass(frozen=True)
class ReceiptResult:
    receipt_id: str
    receipt_item_id: str
    batch_id: str
    transaction_id: str


class PurchaseOrderService:
    """Human-confirmed procurement writes.

    The UI must ask for confirmation before calling these methods. Database
    constraints/procedures remain the final integrity boundary.
    """

    def __init__(self, session: Session):
        self.session = session

    def create_purchase_order(
        self,
        *,
        supplier_id: str,
        pharmacy_id: str,
        employee_id: str,
        order_date: date,
        expected_date: date | None,
        lines: list[PurchaseOrderLineInput],
    ) -> str:
        if not lines:
            raise ValueError("purchase order requires at least one line")
        if expected_date is not None and expected_date < order_date:
            raise ValueError("expected_date cannot precede order_date")

        po_id = _id("PO", 10)
        self.session.execute(
            text(
                """INSERT INTO PurchaseOrder
                   (PurchaseOrderID,SupplierID,PharmacyID,OrderedByEmployeeID,
                    OrderDate,ExpectedDate)
                   VALUES (:po,:supplier,:pharmacy,:employee,:ordered,:expected)"""
            ),
            {
                "po": po_id,
                "supplier": supplier_id,
                "pharmacy": pharmacy_id,
                "employee": employee_id,
                "ordered": order_date,
                "expected": expected_date,
            },
        )

        seen: set[str] = set()
        for line_number, line in enumerate(lines, start=1):
            if line.medication_id in seen:
                raise ValueError("a medication may appear only once per purchase order")
            seen.add(line.medication_id)
            if line.packages_ordered <= 0:
                raise ValueError("packages_ordered must be positive")
            if line.unit_cost < 0:
                raise ValueError("unit_cost cannot be negative")

            package_size = self.session.scalar(
                text("SELECT PackageSize FROM Medication WHERE MedicationID=:mid"),
                {"mid": line.medication_id},
            )
            if package_size is None:
                raise ValueError(f"unknown medication {line.medication_id}")

            self.session.execute(
                text(
                    """INSERT INTO PurchaseOrderItem
                       (POItemID,PurchaseOrderID,LineNumber,MedicationID,
                        PackagesOrdered,PackageSize,UnitCost)
                       VALUES (:item,:po,:line,:mid,:packages,:size,:cost)"""
                ),
                {
                    "item": _id("PI", 12),
                    "po": po_id,
                    "line": line_number,
                    "mid": line.medication_id,
                    "packages": line.packages_ordered,
                    "size": int(package_size),
                    "cost": line.unit_cost,
                },
            )
        return po_id

    def outstanding_lines(self, purchase_order_id: str) -> list[dict]:
        rows = self.session.execute(
            text(
                """SELECT PurchaseOrderID,POItemID,MedicationID,PackagesOrdered,
                          PackagesReceived,
                          GREATEST(PackagesOrdered-PackagesReceived,0) AS PackagesOutstanding,
                          LineStatus
                   FROM vw_po_line_status
                   WHERE PurchaseOrderID=:po
                   ORDER BY POItemID"""
            ),
            {"po": purchase_order_id},
        ).mappings()
        return [dict(r) for r in rows]

    def receive_purchase_order(
        self,
        *,
        purchase_order_id: str,
        employee_id: str,
        receipt_timestamp: datetime,
        lines: list[ReceiptLineInput],
    ) -> list[ReceiptResult]:
        if not lines:
            raise ValueError("receipt requires at least one line")

        po = self.session.execute(
            text(
                """SELECT PurchaseOrderID,SupplierID,PharmacyID
                   FROM PurchaseOrder
                   WHERE PurchaseOrderID=:po
                   FOR UPDATE"""
            ),
            {"po": purchase_order_id},
        ).mappings().one()

        receipt_id = _id("RC", 10)
        self.session.execute(
            text(
                """INSERT INTO Receipt
                   (ReceiptID,PurchaseOrderID,ReceiptTimestamp,ReceivedByEmployeeID)
                   VALUES (:receipt,:po,:ts,:employee)"""
            ),
            {
                "receipt": receipt_id,
                "po": purchase_order_id,
                "ts": receipt_timestamp,
                "employee": employee_id,
            },
        )

        results: list[ReceiptResult] = []
        for line in lines:
            if line.packages_received <= 0:
                raise ValueError("packages_received must be positive")
            if line.expiration_date <= receipt_timestamp.date():
                raise ValueError("expiration_date must be after receipt date")

            item = self.session.execute(
                text(
                    """SELECT POItemID,PurchaseOrderID,MedicationID,PackagesOrdered,
                              PackageSize,UnitCost
                       FROM PurchaseOrderItem
                       WHERE POItemID=:item
                       FOR UPDATE"""
                ),
                {"item": line.po_item_id},
            ).mappings().one()

            if item["PurchaseOrderID"] != purchase_order_id:
                raise ValueError("receipt line does not belong to this purchase order")

            already_received = int(
                self.session.scalar(
                    text(
                        """SELECT COALESCE(SUM(PackagesReceived),0)
                           FROM ReceiptItem
                           WHERE POItemID=:item"""
                    ),
                    {"item": line.po_item_id},
                )
                or 0
            )
            outstanding = int(item["PackagesOrdered"]) - already_received
            if line.packages_received > outstanding:
                raise ValueError(
                    f"receipt exceeds outstanding quantity: "
                    f"{line.packages_received} > {outstanding}"
                )

            receipt_item_id = _id("RI", 12)
            batch_id = _id("BT", 10)
            transaction_id = _id("TX", 12)
            units_received = line.packages_received * int(item["PackageSize"])

            self.session.execute(
                text(
                    """INSERT INTO ReceiptItem
                       (ReceiptItemID,ReceiptID,POItemID,PurchaseOrderID,PackagesReceived)
                       VALUES (:ri,:receipt,:item,:po,:packages)"""
                ),
                {
                    "ri": receipt_item_id,
                    "receipt": receipt_id,
                    "item": line.po_item_id,
                    "po": purchase_order_id,
                    "packages": line.packages_received,
                },
            )
            self.session.execute(
                text(
                    """INSERT INTO InventoryBatch
                       (BatchID,MedicationID,SupplierID,PharmacyID,ReceiptItemID,
                        LotNumber,DateReceived,ExpirationDate,UnitCost)
                       VALUES (:batch,:mid,:supplier,:pharmacy,:ri,
                               :lot,:received,:expiry,:cost)"""
                ),
                {
                    "batch": batch_id,
                    "mid": item["MedicationID"],
                    "supplier": po["SupplierID"],
                    "pharmacy": po["PharmacyID"],
                    "ri": receipt_item_id,
                    "lot": line.lot_number,
                    "received": receipt_timestamp.date(),
                    "expiry": line.expiration_date,
                    "cost": item["UnitCost"],
                },
            )
            self.session.execute(
                text(
                    """INSERT INTO InventoryTransaction
                       (TransactionID,BatchID,TransactionType,QuantityChange,
                        TransactionTimestamp,RxNumber,EmployeeID)
                       VALUES (:tx,:batch,'RECEIPT',:qty,:ts,NULL,:employee)"""
                ),
                {
                    "tx": transaction_id,
                    "batch": batch_id,
                    "qty": units_received,
                    "ts": receipt_timestamp,
                    "employee": employee_id,
                },
            )
            results.append(
                ReceiptResult(
                    receipt_id=receipt_id,
                    receipt_item_id=receipt_item_id,
                    batch_id=batch_id,
                    transaction_id=transaction_id,
                )
            )
        return results
