"""Purchase orders list: see every order, its lines, and receive a line without retyping its IDs."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTableWidget, QVBoxLayout, QWidget
)

from app.catalog import CatalogService, ReportExtras
from app.db import session_scope
from app.ui.dashboard import title_label
from app.ui.widgets import begin_fill, cell, end_fill

PHARMACY_ID = "LOC001"
STATUS_COLORS = {"OPEN": "#B23A48", "PARTIAL": "#E8590C", "RECEIVED": "#1E7F5C"}


class OrdersPage(QWidget):
    receive_requested = Signal(str, str, int)  # order ID, line ID, packages still outstanding
    new_order_requested = Signal()

    def __init__(self, factory):
        super().__init__()
        self.factory = factory
        self.status = QLabel()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        self.orders = QTableWidget(0, 9)
        self.orders.setHorizontalHeaderLabels(["Order", "Supplier", "Ordered", "Expected", "Lines", "Packages ordered", "Packages received", "Outstanding", "Status"])
        self.lines = QTableWidget(0, 7)
        self.lines.setHorizontalHeaderLabels(["Line", "Medication", "Name", "Packages ordered", "Packages received", "Outstanding", "Status"])
        for table in (self.orders, self.lines):
            table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.orders.itemSelectionChanged.connect(self.load_lines)
        self.lines.itemSelectionChanged.connect(self.update_buttons)
        self.new_order = QPushButton("New order")
        self.new_order.setProperty("secondary", True)
        self.new_order.clicked.connect(self.new_order_requested.emit)
        self.receive = QPushButton("Receive this line")
        self.receive.setProperty("primary", True)
        self.receive.setEnabled(False)
        self.receive.clicked.connect(self.request_receive)

        top = QHBoxLayout()
        top.addWidget(title_label("Orders"))
        top.addStretch()
        top.addWidget(self.status)
        top.addWidget(refresh)
        section = QLabel("Lines of the selected order")
        section.setObjectName("section")
        buttons = QHBoxLayout()
        buttons.addWidget(self.new_order)
        buttons.addWidget(self.receive)
        buttons.addStretch()
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.orders, 3)
        layout.addWidget(section)
        layout.addWidget(self.lines, 2)
        layout.addLayout(buttons)
        self.refresh()

    def refresh(self):
        try:
            with session_scope(self.factory) as session:
                rows = ReportExtras(session).purchase_orders(PHARMACY_ID)
        except Exception as exc:
            self.status.setText("Database unavailable")
            QMessageBox.critical(self, "Orders load failed", str(exc))
            return
        begin_fill(self.orders)
        self.orders.setRowCount(len(rows))
        for r, o in enumerate(rows):
            for c, v in enumerate([o["PurchaseOrderID"], o["SupplierID"], o["OrderDate"], o["ExpectedDate"], int(o["LineCount"]),
                                   int(o["PackagesOrdered"]), int(o["PackagesReceived"]), int(o["PackagesOutstanding"]), o["POStatus"]]):
                self.orders.setItem(r, c, cell(v))
            self.orders.item(r, 8).setForeground(QBrush(QColor(STATUS_COLORS[o["POStatus"]])))
        self.orders.resizeColumnsToContents()
        end_fill(self.orders)
        open_orders = sum(1 for o in rows if o["POStatus"] != "RECEIVED")
        self.status.setText(f"{len(rows)} latest orders, {open_orders} not fully received")
        self.lines.setRowCount(0)
        self.update_buttons()
        if rows:
            self.orders.selectRow(0)
            self.load_lines()

    def selected_order(self) -> str:
        row = self.orders.currentRow()
        return self.orders.item(row, 0).text() if row >= 0 and self.orders.item(row, 0) else ""

    def load_lines(self):
        order = self.selected_order()
        if not order:
            return
        try:
            with session_scope(self.factory) as session:
                lines = CatalogService(session).order_lines(order)
        except Exception as exc:
            QMessageBox.critical(self, "Order lines load failed", str(exc))
            return
        begin_fill(self.lines)
        self.lines.setRowCount(len(lines))
        for r, l in enumerate(lines):
            for c, v in enumerate([l["POItemID"], l["MedicationID"], l["DisplayName"], int(l["PackagesOrdered"]), int(l["PackagesReceived"]),
                                   int(l["PackagesOutstanding"]), l["LineStatus"]]):
                self.lines.setItem(r, c, cell(v))
            self.lines.item(r, 6).setForeground(QBrush(QColor(STATUS_COLORS[l["LineStatus"]])))
        self.lines.resizeColumnsToContents()
        end_fill(self.lines)
        if lines:
            self.lines.selectRow(0)
        self.update_buttons()

    def update_buttons(self):
        row = self.lines.currentRow()
        outstanding = int(self.lines.item(row, 5).data(Qt.ItemDataRole.UserRole)) if row >= 0 and self.lines.item(row, 5) else 0
        self.receive.setEnabled(outstanding > 0)

    def request_receive(self):
        row = self.lines.currentRow()
        if row < 0:
            return
        self.receive_requested.emit(self.selected_order(), self.lines.item(row, 0).text(), int(self.lines.item(row, 5).data(Qt.ItemDataRole.UserRole)))
