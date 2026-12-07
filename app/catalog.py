"""Read-only catalog and dashboard services (medication list, lots of a medication, key figures)."""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.reporting import Advisory, AdvisoryService


class CatalogService:
    """Search the medication catalog and show the lots of one medication. Never writes."""

    def __init__(self, session: Session):
        self.session = session

    def medications(self, pharmacy_id: str, search: str = "") -> list[dict]:
        pattern = f"%{search.strip()}%"
        rows = self.session.execute(
            text(
                """SELECT s.MedicationID, s.DisplayName, mf.ManufacturerName AS Manufacturer,
                          m.DosageForm, m.InventoryUOM, m.PackageSize,
                          s.QuantityOnHand, s.UsableQuantity, s.ReorderPoint, s.InventoryValue
                   FROM vw_inventory_summary s
                   JOIN Medication m ON m.MedicationID = s.MedicationID
                   JOIN Manufacturer mf ON mf.ManufacturerID = m.ManufacturerID
                   WHERE s.PharmacyID = :p
                     AND (s.MedicationID LIKE :q OR s.DisplayName LIKE :q OR mf.ManufacturerName LIKE :q)
                   ORDER BY s.DisplayName"""
            ),
            {"p": pharmacy_id, "q": pattern},
        ).mappings()
        return [dict(r) for r in rows]

    def lots(self, pharmacy_id: str, medication_id: str, limit: int = 200) -> list[dict]:
        """Lots of a medication with supplier, dates, balance and whether each can still be dispensed."""
        rows = self.session.execute(
            text(
                """SELECT bb.BatchID, bb.LotNumber, sp.SupplierName AS Supplier, b.DateReceived, bb.ExpirationDate,
                          bb.QuantityOnHand, bb.UnitCost, bb.InventoryValue,
                          CASE WHEN bb.QuantityOnHand <= 0 THEN 'EMPTY'
                               WHEN bb.ExpirationDate <= DATE(c.AsOfTimestamp) THEN 'EXPIRED'
                               ELSE 'USABLE' END AS Status
                   FROM vw_batch_balance bb
                   JOIN InventoryBatch b ON b.BatchID = bb.BatchID
                   JOIN Supplier sp ON sp.SupplierID = b.SupplierID
                   CROSS JOIN vw_reference_clock c
                   WHERE bb.PharmacyID = :p AND bb.MedicationID = :m
                   ORDER BY (bb.QuantityOnHand > 0) DESC, bb.ExpirationDate
                   LIMIT :n"""
            ),
            {"p": pharmacy_id, "m": medication_id, "n": limit},
        ).mappings()
        return [dict(r) for r in rows]


    def lot_ledger(self, batch_id: str) -> list[dict]:
        """Every movement of one lot with the balance after it: the explanation of the lot's stock."""
        rows = self.session.execute(
            text(
                """SELECT t.TransactionTimestamp, t.TransactionType, t.QuantityChange,
                          CAST(SUM(t.QuantityChange) OVER (ORDER BY t.TransactionTimestamp, t.TransactionID) AS SIGNED) AS BalanceAfter,
                          t.EmployeeID, t.RxNumber, t.TransactionID
                   FROM InventoryTransaction t WHERE t.BatchID = :b
                   ORDER BY t.TransactionTimestamp, t.TransactionID"""
            ),
            {"b": batch_id},
        ).mappings()
        return [dict(r) for r in rows]

    def order_lines(self, purchase_order_id: str) -> list[dict]:
        rows = self.session.execute(
            text(
                """SELECT l.POItemID, l.MedicationID, m.DisplayName, l.PackagesOrdered, l.PackagesReceived,
                          l.PackagesOutstanding, l.LineStatus
                   FROM vw_po_line_status l JOIN Medication m ON m.MedicationID = l.MedicationID
                   WHERE l.PurchaseOrderID = :po ORDER BY l.POItemID"""
            ),
            {"po": purchase_order_id},
        ).mappings()
        return [dict(r) for r in rows]


class LookupService:
    """Short lists of IDs with their names, for the auto-complete of the forms."""

    def __init__(self, session: Session):
        self.session = session

    def _pairs(self, sql: str, **params) -> list[tuple[str, str]]:
        return [(r[0], r[1]) for r in self.session.execute(text(sql), params)]

    def medications(self) -> list[tuple[str, str]]:
        return self._pairs("SELECT MedicationID, DisplayName FROM Medication ORDER BY DisplayName")

    def suppliers(self) -> list[tuple[str, str]]:
        return self._pairs("SELECT SupplierID, SupplierName FROM Supplier ORDER BY SupplierName")

    def employees(self) -> list[tuple[str, str]]:
        return self._pairs("SELECT EmployeeID, CONCAT(FirstName, ' ', LastName, ', ', Role) FROM Employee ORDER BY EmployeeID")

    def batches(self, pharmacy_id: str) -> list[tuple[str, str]]:
        """Lots with stock, for the adjustment form."""
        return self._pairs(
            """SELECT bb.BatchID, CONCAT(bb.LotNumber, ', ', m.DisplayName, ', ', bb.QuantityOnHand, ' on hand')
               FROM vw_batch_balance bb JOIN Medication m ON m.MedicationID = bb.MedicationID
               WHERE bb.PharmacyID = :p AND bb.QuantityOnHand > 0 ORDER BY bb.BatchID""", p=pharmacy_id)


class OrderDraftService:
    """Proposes the fields of a purchase order for a medication (read-only). A person still has to confirm the order."""

    def __init__(self, session: Session):
        self.session = session

    def draft(self, pharmacy_id: str, medication_id: str) -> dict:
        from datetime import timedelta
        from app.reporting import ReportingService

        suggested = next((r for r in ReportingService(self.session).reorder_recommendations(pharmacy_id)
                          if r.medication_id == medication_id), None)
        last = self.session.execute(
            text(
                """SELECT po.SupplierID, poi.UnitCost, s.StandardLeadTimeDays
                   FROM PurchaseOrderItem poi JOIN PurchaseOrder po ON po.PurchaseOrderID = poi.PurchaseOrderID
                   JOIN Supplier s ON s.SupplierID = po.SupplierID
                   WHERE poi.MedicationID = :m AND po.PharmacyID = :p
                   ORDER BY po.OrderDate DESC, po.PurchaseOrderID DESC LIMIT 1"""
            ),
            {"m": medication_id, "p": pharmacy_id},
        ).mappings().first()
        as_of = self.session.scalar(text("SELECT DATE(AsOfTimestamp) FROM vw_reference_clock"))
        lead = int(last["StandardLeadTimeDays"]) if last else 2
        return {
            "medication_id": medication_id,
            "supplier_id": last["SupplierID"] if last else "",
            "unit_cost": f"{float(last['UnitCost']):.4f}" if last else "1.0000",
            "packages": max(suggested.suggested_packages, 1) if suggested else 1,
            "order_date": as_of,
            "expected_date": as_of + timedelta(days=max(lead, 1)),
        }


class DashboardService:
    """Key figures, two chart series and the advisory alerts. Never writes."""

    def __init__(self, session: Session):
        self.session = session

    def key_figures(self, pharmacy_id: str) -> dict:
        one = lambda sql: self.session.execute(text(sql), {"p": pharmacy_id}).scalar()  # noqa: E731
        return {
            "as_of": self.session.scalar(text("SELECT AsOfTimestamp FROM vw_reference_clock")),
            "inventory_value": one("SELECT COALESCE(SUM(InventoryValue),0) FROM vw_inventory_summary WHERE PharmacyID=:p"),
            "medications": one("SELECT COUNT(*) FROM vw_inventory_summary WHERE PharmacyID=:p"),
            "below_reorder_point": one("SELECT COUNT(*) FROM vw_reorder_suggestion WHERE PharmacyID=:p AND BelowReorderPoint=1"),
            "expiring_lots": one("SELECT COUNT(*) FROM vw_expiring_60d WHERE PharmacyID=:p"),
            "units_on_order": one("SELECT COALESCE(SUM(UnitsOnOrder),0) FROM vw_units_on_order WHERE PharmacyID=:p"),
            "open_orders": one("SELECT COUNT(*) FROM vw_po_status WHERE PharmacyID=:p AND POStatus <> 'RECEIVED'"),
            "units_dispensed_30d": one("SELECT COALESCE(SUM(UnitsDispensed30d),0) FROM vw_usage_30d WHERE PharmacyID=:p"),
        }

    def top_by_value(self, pharmacy_id: str, n: int = 8) -> list[tuple[str, float]]:
        rows = self.session.execute(
            text("SELECT DisplayName, InventoryValue FROM vw_inventory_summary WHERE PharmacyID=:p ORDER BY InventoryValue DESC LIMIT :n"),
            {"p": pharmacy_id, "n": n},
        )
        return [(r[0], float(r[1])) for r in rows]

    def dispensed_by_month(self, pharmacy_id: str) -> list[tuple[str, int]]:
        rows = self.session.execute(
            text(
                """SELECT DATE_FORMAT(TransactionTimestamp, '%Y-%m') AS month, -SUM(QuantityChange) AS units
                   FROM vw_transaction_detail
                   WHERE PharmacyID = :p AND TransactionType = 'DISPENSE'
                   GROUP BY month ORDER BY month"""
            ),
            {"p": pharmacy_id},
        )
        return [(r[0], int(r[1])) for r in rows]

    def top_usage_30d(self, pharmacy_id: str, n: int = 8) -> list[tuple[str, float]]:
        rows = self.session.execute(
            text(
                """SELECT m.DisplayName, u.UnitsDispensed30d FROM vw_usage_30d u JOIN Medication m ON m.MedicationID = u.MedicationID
                   WHERE u.PharmacyID = :p ORDER BY u.UnitsDispensed30d DESC LIMIT :n"""
            ),
            {"p": pharmacy_id, "n": n},
        )
        return [(r[0], float(r[1])) for r in rows]

    def alerts(self, pharmacy_id: str) -> list[Advisory]:
        return AdvisoryService(self.session).alerts(pharmacy_id)


class ReportExtras:
    """Two more read-only reports: purchase order status and turnover."""

    def __init__(self, session: Session):
        self.session = session

    def purchase_orders(self, pharmacy_id: str, limit: int = 200) -> list[dict]:
        rows = self.session.execute(
            text(
                """SELECT PurchaseOrderID, SupplierID, OrderDate, ExpectedDate, LineCount, PackagesOrdered,
                          PackagesReceived, PackagesOutstanding, POStatus
                   FROM vw_po_status WHERE PharmacyID = :p
                   ORDER BY (POStatus = 'RECEIVED'), OrderDate DESC, PurchaseOrderID DESC LIMIT :n"""
            ),
            {"p": pharmacy_id, "n": limit},
        ).mappings()
        return [dict(r) for r in rows]

    def turnover(self, pharmacy_id: str) -> list[dict]:
        rows = self.session.execute(
            text(
                """SELECT MedicationID, DisplayName, InventoryValue, UnitsDispensed30d,
                          ROUND(DaysOfSupply, 1) AS DaysOfSupply, ROUND(AnnualizedTurnover, 1) AS AnnualizedTurnover
                   FROM vw_inventory_turnover WHERE PharmacyID = :p
                   ORDER BY AnnualizedTurnover IS NULL, AnnualizedTurnover DESC, MedicationID"""
            ),
            {"p": pharmacy_id},
        ).mappings()
        return [dict(r) for r in rows]
