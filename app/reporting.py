"""Read-only reporting, reorder recommendation and advisory services."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from math import ceil

from sqlalchemy import text
from sqlalchemy.orm import Session


@dataclass(frozen=True)
class ReorderRecommendation:
    medication_id: str
    display_name: str
    quantity_on_hand: int
    reorder_point: int
    avg_daily_usage_30d: Decimal
    target_days_on_hand: int
    units_on_order: int
    package_size: int
    suggested_packages: int
    suggested_units: int


@dataclass(frozen=True)
class Advisory:
    kind: str
    medication_id: str
    display_name: str
    priority: str
    message: str


class ReportingService:
    def __init__(self, session: Session):
        self.session = session

    def expiring_batches(self, pharmacy_id: str, days: int = 60) -> list[dict]:
        if days <= 0:
            raise ValueError("days must be positive")
        as_of = self.session.scalar(text("SELECT AsOfTimestamp FROM vw_reference_clock"))
        if as_of is None:
            raise RuntimeError("database reference clock is unavailable")
        cutoff = as_of.date() + timedelta(days=days)
        rows = self.session.execute(
            text(
                """SELECT q.BatchID,q.MedicationID,m.DisplayName,q.LotNumber,
                          q.ExpirationDate,q.QuantityOnHand,
                          DATEDIFF(q.ExpirationDate,:as_of) AS DaysToExpiry
                   FROM vw_fefo_eligible q
                   JOIN Medication m ON m.MedicationID=q.MedicationID
                   WHERE q.PharmacyID=:pharmacy
                     AND q.ExpirationDate<=:cutoff
                   ORDER BY q.ExpirationDate,q.MedicationID"""
            ),
            {"pharmacy": pharmacy_id, "as_of": as_of.date(), "cutoff": cutoff},
        ).mappings()
        return [dict(r) for r in rows]

    def valuation_report(self, pharmacy_id: str) -> list[dict]:
        rows = self.session.execute(
            text(
                """SELECT MedicationID,DisplayName,QuantityOnHand,InventoryValue,
                          EarliestActiveExpiration
                   FROM vw_inventory_summary
                   WHERE PharmacyID=:pharmacy
                   ORDER BY InventoryValue DESC,DisplayName"""
            ),
            {"pharmacy": pharmacy_id},
        ).mappings()
        return [dict(r) for r in rows]

    def activity_report(self, pharmacy_id: str, days: int = 30) -> list[dict]:
        if days <= 0:
            raise ValueError("days must be positive")
        as_of = self.session.scalar(text("SELECT AsOfTimestamp FROM vw_reference_clock"))
        if as_of is None:
            raise RuntimeError("database reference clock is unavailable")
        cutoff = as_of - __import__("datetime").timedelta(days=days)
        rows = self.session.execute(
            text(
                """SELECT t.TransactionType,
                          COUNT(*) AS MovementCount,
                          SUM(t.QuantityChange) AS NetUnits,
                          SUM(ABS(t.QuantityChange)) AS GrossUnits
                   FROM InventoryTransaction t
                   JOIN InventoryBatch b ON b.BatchID=t.BatchID
                   WHERE b.PharmacyID=:pharmacy
                     AND t.TransactionTimestamp>:cutoff
                   GROUP BY t.TransactionType
                   ORDER BY t.TransactionType"""
            ),
            {"pharmacy": pharmacy_id, "cutoff": cutoff},
        ).mappings()
        return [dict(r) for r in rows]

    def transaction_history(
        self,
        pharmacy_id: str,
        medication_id: str | None = None,
        limit: int = 200,
    ) -> list[dict]:
        if limit <= 0:
            raise ValueError("limit must be positive")
        sql = """
            SELECT t.TransactionID,b.MedicationID,m.DisplayName,b.BatchID,b.LotNumber,
                   t.TransactionType,t.QuantityChange,t.TransactionTimestamp,
                   t.RxNumber,t.EmployeeID
            FROM InventoryTransaction t
            JOIN InventoryBatch b ON b.BatchID=t.BatchID
            JOIN Medication m ON m.MedicationID=b.MedicationID
            WHERE b.PharmacyID=:pharmacy
        """
        params: dict[str, object] = {"pharmacy": pharmacy_id, "limit": limit}
        if medication_id:
            sql += " AND b.MedicationID=:medication"
            params["medication"] = medication_id
        sql += " ORDER BY t.TransactionTimestamp DESC,t.TransactionID DESC LIMIT :limit"
        rows = self.session.execute(text(sql), params).mappings()
        return [dict(r) for r in rows]

    def reorder_recommendations(self, pharmacy_id: str) -> list[ReorderRecommendation]:
        rows = self.session.execute(
            text(
                """SELECT s.MedicationID,s.DisplayName,s.QuantityOnHand,
                          s.ReorderPoint,s.TargetDaysOnHand,m.PackageSize,
                          COALESCE(o.UnitsOnOrder,0) AS UnitsOnOrder,
                          COALESCE(u.UnitsDispensed30Days/30.0,0) AS AvgDailyUsage30d
                   FROM vw_inventory_summary s
                   JOIN Medication m ON m.MedicationID=s.MedicationID
                   LEFT JOIN vw_units_on_order o
                     ON o.PharmacyID=s.PharmacyID
                    AND o.MedicationID=s.MedicationID
                   LEFT JOIN (
                     SELECT b.PharmacyID,b.MedicationID,
                            SUM(-t.QuantityChange) AS UnitsDispensed30Days
                     FROM InventoryTransaction t
                     JOIN InventoryBatch b ON b.BatchID=t.BatchID
                     CROSS JOIN vw_reference_clock c
                     WHERE t.TransactionType='DISPENSE'
                       AND t.TransactionTimestamp>
                           DATE_SUB(c.AsOfTimestamp,INTERVAL 30 DAY)
                     GROUP BY b.PharmacyID,b.MedicationID
                   ) u
                     ON u.PharmacyID=s.PharmacyID
                    AND u.MedicationID=s.MedicationID
                   WHERE s.PharmacyID=:pharmacy
                     AND s.QuantityOnHand<=s.ReorderPoint
                   ORDER BY s.QuantityOnHand-s.ReorderPoint,s.DisplayName"""
            ),
            {"pharmacy": pharmacy_id},
        ).mappings()

        recommendations: list[ReorderRecommendation] = []
        for r in rows:
            avg = Decimal(str(r["AvgDailyUsage30d"] or 0))
            target_units = int(
                (avg * int(r["TargetDaysOnHand"])).to_integral_value(
                    rounding=ROUND_CEILING
                )
            )
            raw_need = max(
                target_units - int(r["QuantityOnHand"]) - int(r["UnitsOnOrder"]),
                0,
            )
            package_size = max(int(r["PackageSize"]), 1)
            suggested_packages = ceil(raw_need / package_size) if raw_need else 0
            recommendations.append(
                ReorderRecommendation(
                    medication_id=r["MedicationID"],
                    display_name=r["DisplayName"],
                    quantity_on_hand=int(r["QuantityOnHand"]),
                    reorder_point=int(r["ReorderPoint"]),
                    avg_daily_usage_30d=avg,
                    target_days_on_hand=int(r["TargetDaysOnHand"]),
                    units_on_order=int(r["UnitsOnOrder"]),
                    package_size=package_size,
                    suggested_packages=suggested_packages,
                    suggested_units=suggested_packages * package_size,
                )
            )
        return recommendations


class AdvisoryService:
    """Read-only decision support. Never posts orders or stock movements."""

    def __init__(self, session: Session):
        self.reports = ReportingService(session)

    def alerts(self, pharmacy_id: str) -> list[Advisory]:
        alerts: list[Advisory] = []
        for rec in self.reports.reorder_recommendations(pharmacy_id):
            alerts.append(
                Advisory(
                    kind="LOW_STOCK",
                    medication_id=rec.medication_id,
                    display_name=rec.display_name,
                    priority="HIGH",
                    message=(
                        f"{rec.display_name}: {rec.quantity_on_hand} on hand, "
                        f"{rec.units_on_order} on order. Suggested additional order: "
                        f"{rec.suggested_packages} package(s) "
                        f"({rec.suggested_units} units)."
                    ),
                )
            )

        for row in self.reports.expiring_batches(pharmacy_id, 60):
            alerts.append(
                Advisory(
                    kind="EXPIRING_SOON",
                    medication_id=row["MedicationID"],
                    display_name=row["DisplayName"],
                    priority="MEDIUM",
                    message=(
                        f"Lot {row['LotNumber']} has {row['QuantityOnHand']} units "
                        f"and expires in {row['DaysToExpiry']} day(s)."
                    ),
                )
            )

        rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
        return sorted(alerts, key=lambda x:(rank.get(x.priority,9),x.display_name,x.kind))
