"""Atomic stock adjustment service."""
from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from .dto import MovementResult
from .repositories import InventoryRepository


class AdjustmentService:
    def __init__(self, session: Session):
        self.session = session
        self.repo = InventoryRepository(session)

    def adjust(
        self,
        *,
        batch_id: str,
        quantity_delta: int,
        employee_id: str,
        at: datetime | None = None,
    ) -> MovementResult:
        if quantity_delta == 0:
            raise ValueError("quantity_delta cannot be zero")

        current = self.repo.batch_balance_for_update(batch_id)
        if current + quantity_delta < 0:
            raise ValueError("adjustment would create a negative batch balance")

        transaction_id = "TX" + uuid4().hex[:12].upper()
        transaction_type = "ADJUSTMENT_POS" if quantity_delta > 0 else "ADJUSTMENT_NEG"
        timestamp = at or self.repo.reference_timestamp()

        self.session.execute(
            text(
                """INSERT INTO InventoryTransaction
                   (TransactionID,BatchID,TransactionType,QuantityChange,
                    TransactionTimestamp,RxNumber,EmployeeID)
                   VALUES (:tx,:batch,:type,:delta,:ts,NULL,:employee)"""
            ),
            {
                "tx": transaction_id,
                "batch": batch_id,
                "type": transaction_type,
                "delta": quantity_delta,
                "ts": timestamp,
                "employee": employee_id,
            },
        )
        return MovementResult(
            transaction_id=transaction_id,
            batch_id=batch_id,
            quantity_change=quantity_delta,
            resulting_balance=current + quantity_delta,
        )
