from __future__ import annotations

from datetime import date, datetime

import pytest

from app.dto import EligibleBatch
from app.services import InsufficientStockError, InventoryService


class FakeRepo:
    def __init__(self):
        self.balances = {"B1": 5, "B2": 7}

    def reference_timestamp(self) -> datetime:
        return datetime(2016, 11, 7, 12, 0, 0)

    def eligible_batches(self, pharmacy_id: str, medication_id: str, at=None):
        self.last_at = at
        return [
            EligibleBatch("B1", pharmacy_id, medication_id, "LOT1", date(2017, 1, 1), 5),
            EligibleBatch("B2", pharmacy_id, medication_id, "LOT2", date(2017, 2, 1), 7),
        ]

    def batch_balance_for_update(self, batch_id: str) -> int:
        return self.balances[batch_id]


class FakeSession:
    def __init__(self):
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((str(sql), params))


def build_service():
    session = FakeSession()
    service = InventoryService(session)  # type: ignore[arg-type]
    service.repo = FakeRepo()  # type: ignore[assignment]
    return service, session


def test_dispense_uses_fefo_and_splits_across_batches():
    service, session = build_service()
    result = service.dispense(
        pharmacy_id="LOC001",
        medication_id="MED001",
        quantity=8,
        rx_number="RX100",
        employee_id="EMP003",
    )
    assert [r.batch_id for r in result] == ["B1", "B2"]
    assert [r.quantity_change for r in result] == [-5, -3]
    assert len(session.executed) == 2


def test_dispense_uses_fixture_clock_when_time_not_supplied():
    service, session = build_service()
    service.dispense(
        pharmacy_id="LOC001",
        medication_id="MED001",
        quantity=1,
        rx_number="RX101",
        employee_id="EMP003",
    )
    params = session.executed[0][1]
    assert params["transaction_timestamp"] == datetime(2016, 11, 7, 12, 0, 0)


def test_dispense_rejects_insufficient_stock_before_writes():
    service, session = build_service()
    with pytest.raises(InsufficientStockError):
        service.dispense(
            pharmacy_id="LOC001",
            medication_id="MED001",
            quantity=13,
            rx_number="RX100",
            employee_id="EMP003",
        )
    assert session.executed == []


def test_dispense_requires_positive_quantity():
    service, _ = build_service()
    with pytest.raises(ValueError):
        service.dispense(
            pharmacy_id="LOC001",
            medication_id="MED001",
            quantity=0,
            rx_number="RX100",
            employee_id="EMP003",
        )


# --- the dispense against the current schema ---------------------------------------------------
from sqlalchemy.exc import OperationalError  # noqa: E402


class RefusingSession(FakeSession):
    """A session whose INSERT is refused by the database."""

    def __init__(self, error):
        super().__init__()
        self.error = error

    def execute(self, sql, params=None):
        raise self.error


def test_dispense_insert_only_names_columns_that_exist():
    """ReceiptItemID was removed from InventoryTransaction; the dispense must not name it."""
    service, session = build_service()
    service.dispense(
        pharmacy_id="LOC001", medication_id="MED001", quantity=1, rx_number="RX200", employee_id="EMP003",
    )
    sql = session.executed[0][0]
    assert "ReceiptItemID" not in sql
    assert "'DISPENSE'" in sql and "RxNumber" in sql
    assert "receipt_item_id" not in session.executed[0][1]


def test_a_negative_balance_refused_by_the_database_becomes_an_insufficient_stock_error():
    service, _ = build_service()
    service.session = RefusingSession(OperationalError(
        "INSERT", {}, Exception(1644, "Inventory movement would create a negative batch balance")))
    with pytest.raises(InsufficientStockError):
        service.dispense(
            pharmacy_id="LOC001", medication_id="MED001", quantity=1, rx_number="RX201", employee_id="EMP003",
        )


def test_other_database_errors_are_not_hidden():
    service, _ = build_service()
    service.session = RefusingSession(OperationalError("INSERT", {}, Exception(1062, "Duplicate entry")))
    with pytest.raises(OperationalError):
        service.dispense(
            pharmacy_id="LOC001", medication_id="MED001", quantity=1, rx_number="RX202", employee_id="EMP003",
        )


def test_an_explicit_time_is_passed_on_so_the_lots_are_judged_at_that_time():
    service, _ = build_service()
    moment = datetime(2016, 5, 1, 8, 0, 0)
    service.dispense(pharmacy_id="LOC001", medication_id="MED001", quantity=1, rx_number="RX203",
                     employee_id="EMP003", at=moment)
    assert service.repo.last_at == moment


def test_without_a_time_the_database_queue_is_used():
    service, _ = build_service()
    service.dispense(pharmacy_id="LOC001", medication_id="MED001", quantity=1, rx_number="RX204", employee_id="EMP003")
    assert service.repo.last_at is None
