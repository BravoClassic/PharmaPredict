"""Non-destructive Phase III smoke test for the seeded PharmaPredict database.

Runs read checks and exercises write services inside transactions that are rolled back.
Usage:
    python scripts/demo_smoke.py
"""
from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so that "app" can be imported when run as a script

from app.adjustments import AdjustmentService
from app.db import make_session_factory
from app.reporting import ReportingService
from app.services import InventoryService


PHARMACY_ID = "LOC001"


def main() -> int:
    factory = make_session_factory()

    with factory() as session:
        med_count = session.scalar(text("SELECT COUNT(*) FROM Medication"))
        txn_count = session.scalar(text("SELECT COUNT(*) FROM InventoryTransaction"))
        inventory_rows = session.scalar(
            text("SELECT COUNT(*) FROM vw_inventory_summary WHERE PharmacyID=:p"),
            {"p": PHARMACY_ID},
        )
        low_stock = session.scalar(
            text("SELECT COUNT(*) FROM vw_low_stock WHERE PharmacyID=:p"),
            {"p": PHARMACY_ID},
        )
        expiring = session.scalar(
            text("SELECT COUNT(*) FROM vw_expiring_60d WHERE PharmacyID=:p"),
            {"p": PHARMACY_ID},
        )
        valuation = session.scalar(
            text("SELECT COALESCE(SUM(InventoryValue),0) FROM vw_inventory_summary WHERE PharmacyID=:p"),
            {"p": PHARMACY_ID},
        )

        print(f"Medication rows: {med_count}")
        print(f"Inventory transactions: {txn_count}")
        print(f"Inventory summary rows: {inventory_rows}")
        print(f"Low-stock candidates: {low_stock}")
        print(f"Expiring <=60d batches: {expiring}")
        print("Inventory valuation: $" + format(Decimal(valuation or 0), ",.2f"))

        candidate = session.execute(
            text(
                """SELECT MedicationID
                   FROM vw_fefo_queue
                   WHERE PharmacyID=:p
                   ORDER BY QuantityOnHand DESC
                   LIMIT 1"""
            ),
            {"p": PHARMACY_ID},
        ).scalar_one()

        fefo = InventoryService(session).fefo_batches(PHARMACY_ID, candidate)
        if not fefo:
            raise RuntimeError(f"No FEFO-eligible batch found for {candidate}")
        print(
            f"FEFO sample: {candidate} -> {fefo[0].batch_id} "
            f"(expires {fefo[0].expiration_date}, {fefo[0].quantity_on_hand} units)"
        )

        reports = ReportingService(session)
        if not reports.valuation_report(PHARMACY_ID):
            raise RuntimeError("Valuation report returned no rows")
        reports.transaction_history(PHARMACY_ID, limit=5)

    with factory() as session:
        batch_id = session.execute(
            text(
                """SELECT BatchID
                   FROM vw_batch_balance
                   WHERE QuantityOnHand>0
                   ORDER BY QuantityOnHand DESC
                   LIMIT 1"""
            )
        ).scalar_one()
        result = AdjustmentService(session).adjust(
            batch_id=batch_id,
            quantity_delta=1,
            employee_id="EMP002",
        )
        print(
            f"Adjustment service check (rolled back): {batch_id} "
            f"would become {result.resulting_balance}"
        )
        session.rollback()

    with factory() as session:
        med_id = session.execute(
            text(
                """SELECT MedicationID
                   FROM vw_fefo_queue
                   WHERE PharmacyID=:p
                   ORDER BY QuantityOnHand DESC
                   LIMIT 1"""
            ),
            {"p": PHARMACY_ID},
        ).scalar_one()
        result = InventoryService(session).dispense(
            pharmacy_id=PHARMACY_ID,
            medication_id=med_id,
            quantity=1,
            rx_number="SMOKE-RX",
            employee_id="EMP003",
        )
        print(
            "Dispense service check (rolled back): "
            + ", ".join(f"{r.batch_id} {-r.quantity_change} unit" for r in result)
        )
        session.rollback()

    print("SMOKE TEST: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
