"""Expiry screen: lots that must be written off, lots about to expire, and the write-off of an expired lot."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget, QVBoxLayout, QWidget
)

from app.db import run_with_retry, session_scope
from app.lifecycle import LifecycleService
from app.reporting import ReportingService
from app.ui.dashboard import title_label
from app.ui.widgets import begin_fill, cell, end_fill

PHARMACY_ID = "LOC001"


class ExpiryPage(QWidget):
    def __init__(self, factory, on_success):
        super().__init__()
        self.factory = factory
        self.on_success = on_success
        self.status = QLabel()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)

        self.expired = QTableWidget(0, 7)
        self.expired.setHorizontalHeaderLabels(["Batch", "Medication", "Name", "Lot", "Expired on", "Units", "Value"])
        self.soon = QTableWidget(0, 6)
        self.soon.setHorizontalHeaderLabels(["Batch", "Name", "Lot", "Expires", "Units", "Days to expiry"])
        for table in (self.expired, self.soon):
            table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.expired.itemSelectionChanged.connect(self.update_button)
        self.empty = QLabel()
        self.empty.setObjectName("section")
        self.employee = QLineEdit("EMP002")
        self.write_off = QPushButton("Write off selected lot")
        self.write_off.setProperty("primary", True)
        self.write_off.setEnabled(False)
        self.write_off.clicked.connect(self.submit)

        top = QHBoxLayout()
        top.addWidget(title_label("Expiry"))
        top.addStretch()
        top.addWidget(self.status)
        top.addWidget(refresh)
        head = QLabel("Expired lots that still hold stock")
        head.setObjectName("section")
        soon_head = QLabel("Lots that expire within 60 days")
        soon_head.setObjectName("section")
        action = QHBoxLayout()
        action.addWidget(QLabel("Employee ID"))
        action.addWidget(self.employee)
        action.addWidget(self.write_off)
        action.addStretch()
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(head)
        layout.addWidget(self.empty)
        layout.addWidget(self.expired, 2)
        layout.addLayout(action)
        layout.addWidget(soon_head)
        layout.addWidget(self.soon, 2)
        self.refresh()

    def refresh(self):
        try:
            with session_scope(self.factory) as session:
                expired = LifecycleService(session).expired_lots(PHARMACY_ID)
                soon = ReportingService(session).expiring_batches(PHARMACY_ID, 60)
        except Exception as exc:
            self.status.setText("Database unavailable")
            QMessageBox.critical(self, "Expiry load failed", str(exc))
            return
        begin_fill(self.expired)
        self.expired.setRowCount(len(expired))
        for r, e in enumerate(expired):
            for c, v in enumerate([e["BatchID"], e["MedicationID"], e["DisplayName"], e["LotNumber"], e["ExpirationDate"], int(e["QuantityOnHand"])]):
                self.expired.setItem(r, c, cell(v))
            self.expired.setItem(r, 6, cell(e["InventoryValue"], "money"))
        self.expired.resizeColumnsToContents()
        end_fill(self.expired)
        begin_fill(self.soon)
        self.soon.setRowCount(len(soon))
        for r, s in enumerate(soon):
            for c, v in enumerate([s["BatchID"], s["DisplayName"], s["LotNumber"], s["ExpirationDate"], int(s["QuantityOnHand"]), int(s["DaysToExpiry"])]):
                self.soon.setItem(r, c, cell(v))
        self.soon.resizeColumnsToContents()
        end_fill(self.soon)
        self.empty.setText("" if expired else "No expired stock: there is nothing to write off.")
        self.status.setText(f"{len(expired)} expired, {len(soon)} expiring soon")
        self.update_button()

    def update_button(self):
        self.write_off.setEnabled(self.expired.currentRow() >= 0 and self.expired.item(self.expired.currentRow(), 0) is not None)

    def submit(self):
        row = self.expired.currentRow()
        employee = self.employee.text().strip()
        if row < 0 or not employee:
            QMessageBox.warning(self, "Missing fields", "Select an expired lot and enter the employee ID.")
            return
        batch = self.expired.item(row, 0).text()
        units = int(self.expired.item(row, 5).data(Qt.ItemDataRole.UserRole))
        answer = QMessageBox.question(
            self, "Confirm write-off",
            f"Write off {units:,} unit(s) of lot {self.expired.item(row, 3).text()} ({batch}) as expired? The movement cannot be edited afterwards.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            result = run_with_retry(self.factory, lambda session: LifecycleService(session).write_off(batch_id=batch, employee_id=employee))
            QMessageBox.information(self, "Write-off posted", f"Movement {result.transaction_id}: {result.quantity_change:,} unit(s). The lot balance is now 0.")
            self.on_success()
            self.refresh()
        except Exception as exc:
            QMessageBox.critical(self, "Write-off failed", str(exc))
