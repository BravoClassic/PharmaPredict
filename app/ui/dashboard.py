"""Dashboard and medication catalog screens. Both are read-only."""
from __future__ import annotations

from PySide6.QtCharts import QBarCategoryAxis, QBarSeries, QBarSet, QChart, QChartView, QValueAxis
from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget
)

from app.catalog import CatalogService, DashboardService
from app.db import session_scope

PHARMACY_ID = "LOC001"


def cell(value: object) -> QTableWidgetItem:
    item = QTableWidgetItem("" if value is None else str(value))
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


def title_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet("font-size:22px;font-weight:600;")
    return label


def bar_chart(title: str, categories: list[str], values: list[float], color: str) -> QChartView:
    bars = QBarSet(title)
    bars.append(values)
    bars.setColor(color)
    series = QBarSeries()
    series.append(bars)
    chart = QChart()
    chart.addSeries(series)
    chart.setTitle(title)
    chart.legend().setVisible(False)
    axis_x = QBarCategoryAxis()
    axis_x.append(categories)
    axis_x.setLabelsAngle(-45)
    if max(len(c) for c in categories) <= 5:
        axis_x.setLabelsVisible(False)  # the months are named in the chart title; short labels get cut off
    chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
    series.attachAxis(axis_x)
    axis_y = QValueAxis()
    axis_y.setRange(0, max(values) * 1.1 if values else 1)
    axis_y.setLabelFormat("%.0f")
    chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
    series.attachAxis(axis_y)
    view = QChartView(chart)
    view.setRenderHint(QPainter.RenderHint.Antialiasing)
    return view


class KpiCard(QFrame):
    def __init__(self, caption: str):
        super().__init__()
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.value = QLabel("-")
        self.value.setStyleSheet("font-size:24px;font-weight:700;")
        small = QLabel(caption)
        small.setStyleSheet("color:#555;")
        layout = QVBoxLayout(self)
        layout.addWidget(self.value)
        layout.addWidget(small)

    def set(self, text: str) -> None:
        self.value.setText(text)


class DashboardPage(QWidget):
    def __init__(self, factory):
        super().__init__()
        self.factory = factory
        self.status = QLabel()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)

        top = QHBoxLayout()
        top.addWidget(title_label("Dashboard"))
        top.addStretch()
        top.addWidget(self.status)
        top.addWidget(refresh)

        names = ["Inventory value", "Medications", "Below reorder point", "Lots expiring in 60 days",
                 "Units on order", "Open purchase orders", "Units dispensed, last 30 days"]
        self.cards = {n: KpiCard(n) for n in names}
        grid = QGridLayout()
        for i, n in enumerate(names):
            grid.addWidget(self.cards[n], 0, i)

        self.charts = QHBoxLayout()
        self.alerts = QTableWidget(0, 4)
        self.alerts.setHorizontalHeaderLabels(["Priority", "Type", "Medication", "Message"])
        self.alerts.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.alerts.setMaximumHeight(170)
        self.alerts.horizontalHeader().setStretchLastSection(True)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(grid)
        layout.addLayout(self.charts, 1)
        layout.addWidget(QLabel("Alerts (advisory only: nothing is ordered or posted automatically)"))
        layout.addWidget(self.alerts)
        self.refresh()

    def refresh(self):
        try:
            with session_scope(self.factory) as session:
                svc = DashboardService(session)
                figures = svc.key_figures(PHARMACY_ID)
                top = svc.top_by_value(PHARMACY_ID)
                monthly = svc.dispensed_by_month(PHARMACY_ID)
                alerts = svc.alerts(PHARMACY_ID)
        except Exception as exc:
            self.status.setText("Database unavailable")
            QMessageBox.critical(self, "Dashboard load failed", str(exc))
            return
        self.status.setText(f"Data as of {figures['as_of']}")
        self.cards["Inventory value"].set("$" + format(float(figures["inventory_value"]), ",.0f"))
        self.cards["Medications"].set(str(figures["medications"]))
        self.cards["Below reorder point"].set(str(figures["below_reorder_point"]))
        self.cards["Lots expiring in 60 days"].set(str(figures["expiring_lots"]))
        self.cards["Units on order"].set(format(int(figures["units_on_order"]), ","))
        self.cards["Open purchase orders"].set(str(figures["open_orders"]))
        self.cards["Units dispensed, last 30 days"].set(format(int(figures["units_dispensed_30d"]), ","))
        while self.charts.count():
            item = self.charts.takeAt(0)
            if item.widget():
                item.widget().setParent(None)  # leave the layout at once, so no old chart stays on screen
        self.charts.addWidget(bar_chart("Inventory value of the top 8 medications ($)", [n[:18] for n, _ in top], [v for _, v in top], "#0E4D5B"))
        self.charts.addWidget(bar_chart(f"Units dispensed per month, {monthly[0][0]} to {monthly[-1][0]}" if monthly else "Units dispensed per month", [f"{m[5:7]}/{m[2:4]}" for m, _ in monthly], [u for _, u in monthly], "#2A9D8F"))
        self.alerts.setRowCount(len(alerts))
        for r, a in enumerate(alerts):
            for c, v in enumerate([a.priority, a.kind, a.display_name, a.message]):
                self.alerts.setItem(r, c, cell(v))
        self.alerts.resizeColumnsToContents()
        self.alerts.horizontalHeader().setStretchLastSection(True)


class CatalogPage(QWidget):
    def __init__(self, factory):
        super().__init__()
        self.factory = factory
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by ID, name or manufacturer")
        self.search.textChanged.connect(self.load_medications)
        self.status = QLabel()
        self.medications = QTableWidget(0, 8)
        self.medications.setHorizontalHeaderLabels(["Medication", "Name", "Manufacturer", "Form", "Package", "On hand", "Usable", "Reorder point"])
        self.medications.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.medications.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.medications.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.medications.itemSelectionChanged.connect(self.load_lots)
        self.lots = QTableWidget(0, 7)
        self.lots.setHorizontalHeaderLabels(["Lot", "Supplier", "Received", "Expires", "On hand", "Unit cost", "Status"])
        self.lots.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.lot_title = QLabel("Lots of the selected medication")
        self.lot_title.setStyleSheet("font-weight:600;")

        top = QHBoxLayout()
        top.addWidget(title_label("Medications"))
        top.addStretch()
        top.addWidget(self.search, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.status)
        layout.addWidget(self.medications, 3)
        layout.addWidget(self.lot_title)
        layout.addWidget(self.lots, 2)
        self.rows: list[dict] = []
        self.load_medications()

    def load_medications(self):
        try:
            with session_scope(self.factory) as session:
                self.rows = CatalogService(session).medications(PHARMACY_ID, self.search.text())
        except Exception as exc:
            self.status.setText("Database unavailable")
            QMessageBox.critical(self, "Catalog load failed", str(exc))
            return
        self.medications.setRowCount(len(self.rows))
        for r, row in enumerate(self.rows):
            package = f"{row['PackageSize']} {row['InventoryUOM'].lower()}"
            for c, v in enumerate([row["MedicationID"], row["DisplayName"], row["Manufacturer"], row["DosageForm"], package,
                                   row["QuantityOnHand"], row["UsableQuantity"], row["ReorderPoint"]]):
                self.medications.setItem(r, c, cell(v))
        self.medications.resizeColumnsToContents()
        self.status.setText(f"{len(self.rows)} medication(s)")
        self.lots.setRowCount(0)
        if self.rows:
            self.medications.selectRow(0)
            self.load_lots()  # the selection may not change, so load the lots explicitly

    def load_lots(self):
        selected = self.medications.selectionModel().selectedRows()
        if not selected:
            return
        row = self.rows[selected[0].row()]
        try:
            with session_scope(self.factory) as session:
                lots = CatalogService(session).lots(PHARMACY_ID, row["MedicationID"])
        except Exception as exc:
            QMessageBox.critical(self, "Lot load failed", str(exc))
            return
        self.lot_title.setText(f"Lots of {row['DisplayName']} ({len(lots)})")
        self.lots.setRowCount(len(lots))
        for r, lot in enumerate(lots):
            for c, v in enumerate([lot["LotNumber"], lot["Supplier"], lot["DateReceived"], lot["ExpirationDate"], lot["QuantityOnHand"],
                                   f"${float(lot['UnitCost']):,.4f}", lot["Status"]]):
                self.lots.setItem(r, c, cell(v))
        self.lots.resizeColumnsToContents()
