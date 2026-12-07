"""Write off expired stock (the EXPIRATION movement of the ledger)."""
from __future__ import annotations

from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from .dto import MovementResult
from .repositories import InventoryRepository


class LifecycleService:
    def __init__(self, session: Session):
        self.session = session
        self.repo = InventoryRepository(session)

    def expired_lots(self, pharmacy_id: str) -> list[dict]:
        """Lots that have expired at the reference time and still hold stock: what has to be written off."""
        rows = self.session.execute(
            text(
                """SELECT bb.BatchID, bb.MedicationID, m.DisplayName, bb.LotNumber, bb.ExpirationDate,
                          bb.QuantityOnHand, bb.InventoryValue
                   FROM vw_batch_balance bb JOIN Medication m ON m.MedicationID = bb.MedicationID
                   CROSS JOIN vw_reference_clock c
                   WHERE bb.PharmacyID = :p AND bb.QuantityOnHand > 0 AND bb.ExpirationDate <= DATE(c.AsOfTimestamp)
                   ORDER BY bb.ExpirationDate, bb.BatchID"""
            ),
            {"p": pharmacy_id},
        ).mappings()
        return [dict(r) for r in rows]

    def write_off(self, *, batch_id: str, employee_id: str) -> MovementResult:
        """Post an EXPIRATION movement that takes the whole remaining stock of an expired lot out of the balance."""
        row = self.session.execute(
            text("SELECT ExpirationDate, DATE(c.AsOfTimestamp) AS today FROM InventoryBatch b CROSS JOIN vw_reference_clock c WHERE b.BatchID = :b"),
            {"b": batch_id},
        ).mappings().first()
        if row is None:
            raise ValueError(f"unknown batch {batch_id}")
        if row["ExpirationDate"] > row["today"]:
            raise ValueError("the lot has not expired yet, so it cannot be written off")
        balance = self.repo.batch_balance_for_update(batch_id)
        if balance <= 0:
            raise ValueError("the lot has no stock to write off")
        transaction_id = "TX" + uuid4().hex[:12].upper()
        self.session.execute(
            text(
                """INSERT INTO InventoryTransaction (TransactionID,BatchID,TransactionType,QuantityChange,
                          TransactionTimestamp,RxNumber,EmployeeID)
                   VALUES (:tx,:batch,'EXPIRATION',:delta,:ts,NULL,:employee)"""
            ),
            {"tx": transaction_id, "batch": batch_id, "delta": -balance, "ts": self.repo.reference_timestamp(), "employee": employee_id},
        )
        return MovementResult(transaction_id=transaction_id, batch_id=batch_id, quantity_change=-balance, resulting_balance=0)
