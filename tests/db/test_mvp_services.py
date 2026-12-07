"""Integration coverage for the deadline MVP service layer."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import text

from app.adjustments import AdjustmentService
from app.db import make_session_factory, session_scope
from app.purchasing import PurchaseOrderLineInput, PurchaseOrderService, ReceiptLineInput
from app.reporting import AdvisoryService, ReportingService


def ids(stock):
    with stock.connect() as conn:
        supplier = conn.scalar(text("SELECT SupplierID FROM Supplier ORDER BY SupplierID LIMIT 1"))
        employee = conn.scalar(text("SELECT EmployeeID FROM Employee ORDER BY EmployeeID LIMIT 1"))
        pharmacy = conn.scalar(text("SELECT PharmacyID FROM Pharmacy ORDER BY PharmacyID LIMIT 1"))
        medication = conn.scalar(text("SELECT MedicationID FROM Medication ORDER BY MedicationID LIMIT 1"))
        conn.rollback()
    return supplier, employee, pharmacy, medication


def test_purchase_order_and_partial_receipt_create_real_inventory(stock):
    factory = make_session_factory(stock)
    supplier, employee, pharmacy, medication = ids(stock)

    with session_scope(factory) as session:
        svc = PurchaseOrderService(session)
        po_id = svc.create_purchase_order(
            supplier_id=supplier,
            pharmacy_id=pharmacy,
            employee_id=employee,
            order_date=date(2015, 11, 5),
            expected_date=date(2015, 11, 7),
            lines=[
                PurchaseOrderLineInput(
                    medication_id=medication,
                    packages_ordered=2,
                    unit_cost=Decimal("1.2500"),
                )
            ],
        )
        outstanding = svc.outstanding_lines(po_id)
        assert len(outstanding) == 1
        assert int(outstanding[0]["PackagesOutstanding"]) == 2
        po_item_id = outstanding[0]["POItemID"]

    with session_scope(factory) as session:
        results = PurchaseOrderService(session).receive_purchase_order(
            purchase_order_id=po_id,
            employee_id=employee,
            receipt_timestamp=datetime(2015, 11, 6, 10, 30),
            lines=[
                ReceiptLineInput(
                    po_item_id=po_item_id,
                    packages_received=1,
                    lot_number="MVP-TEST-LOT-001",
                    expiration_date=date(2017, 12, 31),
                )
            ],
        )
        assert len(results) == 1
        batch_id = results[0].batch_id

    with stock.connect() as conn:
        status = conn.execute(
            text(
                """SELECT PackagesReceived,LineStatus
                   FROM vw_po_line_status
                   WHERE PurchaseOrderID=:po AND POItemID=:item"""
            ),
            {"po": po_id, "item": po_item_id},
        ).one()
        assert int(status.PackagesReceived) == 1
        assert status.LineStatus == "PARTIAL"

        movement = conn.execute(
            text(
                """SELECT TransactionType,QuantityChange
                   FROM InventoryTransaction
                   WHERE BatchID=:batch"""
            ),
            {"batch": batch_id},
        ).one()
        assert movement.TransactionType == "RECEIPT"
        assert int(movement.QuantityChange) > 0
        conn.rollback()


def test_adjustment_service_posts_signed_movement_and_updates_balance(stock):
    factory = make_session_factory(stock)

    with stock.connect() as conn:
        before = int(
            conn.scalar(
                text(
                    "SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID='BAT00001'"
                )
            )
        )
        conn.rollback()

    with session_scope(factory) as session:
        result = AdjustmentService(session).adjust(
            batch_id="BAT00001",
            quantity_delta=1,
            employee_id="EMP001",
        )
        assert result.resulting_balance == before + 1

    with stock.connect() as conn:
        after = int(
            conn.scalar(
                text(
                    "SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID='BAT00001'"
                )
            )
        )
        adjustment_count = int(
            conn.scalar(
                text(
                    """SELECT COUNT(*)
                       FROM InventoryTransaction
                       WHERE BatchID='BAT00001'
                         AND TransactionType='ADJUSTMENT_POS'"""
                )
            )
        )
        conn.rollback()

    assert after == before + 1
    assert adjustment_count == 1


def test_reporting_and_advisory_services_read_real_views(stock):
    factory = make_session_factory(stock)
    _, _, pharmacy, _ = ids(stock)

    with session_scope(factory) as session:
        reports = ReportingService(session)

        valuation = reports.valuation_report(pharmacy)
        assert valuation
        assert sum(float(row["InventoryValue"]) for row in valuation) > 0

        history = reports.transaction_history(pharmacy, limit=5)
        assert history
        assert len(history) <= 5

        activity = reports.activity_report(pharmacy, days=30)
        assert activity

        expiring = reports.expiring_batches(pharmacy, days=500)
        assert isinstance(expiring, list)

        reorder = reports.reorder_recommendations(pharmacy)
        assert isinstance(reorder, list)

        advisories = AdvisoryService(session).alerts(pharmacy)
        assert isinstance(advisories, list)
