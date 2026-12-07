"""Dashboard and medication catalog screens. Both are read-only."""
from __future__ import annotations

from PySide6.QtCharts import QBarCategoryAxis, QDateTimeAxis, QLineSeries, QBarSeries, QHorizontalBarSeries, QBarSet, QChart, QChartView, QValueAxis
from PySide6.QtCore import QDate, QDateTime, QTime, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QCursor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTabWidget, QTableWidget, QToolTip, QVBoxLayout, QWidget
)

from app.catalog import CatalogService, DashboardService
from app.db import session_scope
from app.ui.widgets import begin_fill, cell, end_fill

PHARMACY_ID = "LOC001"


def title_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("title")
    return label


def new_chart_view() -> QChartView:
    """A chart view that is created once and refilled on every refresh (replacing the widget breaks the layout)."""
    view = QChartView(QChart())
    view.setRenderHint(QPainter.RenderHint.Antialiasing)
    view.setStyleSheet("background: #F4F8F9; border: none;")
    view.chart().setAnimationOptions(QChart.AnimationOption.NoAnimation)
    view.chart().legend().setVisible(False)
    return view


def fill_month_chart(view: QChartView, title: str, months: list[str], values: list[float]) -> None:
    """Units per month as a line on a date axis ('Oct 15'): date labels are never cut and never repeat."""
    chart = view.chart()
    chart.removeAllSeries()
    if not hasattr(view, "axes_pair"):
        axis_x, axis_y = QDateTimeAxis(), QValueAxis()
        small = axis_x.labelsFont()
        small.setPointSize(8)
        axis_x.setLabelsFont(small)
        axis_y.setLabelsFont(small)
        axis_x.setFormat("MMM yy")
        axis_x.setTickCount(5)
        axis_y.setLabelFormat("%.0f")
        axis_y.setTickCount(4)
        chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
        chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
        view.axes_pair = (axis_x, axis_y)
    axis_x, axis_y = view.axes_pair
    points = [QDateTime(QDate(int(m[:4]), int(m[5:7]), 1), QTime(0, 0)).toMSecsSinceEpoch() for m in months]
    series = QLineSeries()
    series.setColor(QColor("#2A9D8F"))
    pen = series.pen()
    pen.setWidth(3)
    series.setPen(pen)
    series.setPointsVisible(True)
    for x, y in zip(points, values):
        series.append(x, y)
    series.hovered.connect(lambda point, state: QToolTip.showText(QCursor.pos(), f"{QDateTime.fromMSecsSinceEpoch(int(point.x())).toString('MMMM yyyy')}: {point.y():,.0f} units") if state else QToolTip.hideText())
    chart.addSeries(series)
    chart.setTitle(title)
    if points:
        axis_x.setRange(QDateTime.fromMSecsSinceEpoch(points[0]), QDateTime.fromMSecsSinceEpoch(points[-1]))
    axis_y.setRange(0, max(values) * 1.1 if values else 1)
    series.attachAxis(axis_x)
    series.attachAxis(axis_y)


def fill_bar_chart(view: QChartView, title: str, categories: list[str], values: list[float], color: str, tips: list[str] | None = None,
                   horizontal: bool = False) -> None:
    """Bars with readable labels: names go on a horizontal chart (largest on top), months on a vertical one with upright labels.

    The two axes are created once per view and reused: removing and adding axes leaves the old labels drawn under the new ones."""
    tips = tips or categories
    if horizontal:  # a horizontal bar chart draws the first category at the bottom, so reverse the lists
        categories, values, tips = categories[::-1], values[::-1], tips[::-1]
    chart = view.chart()
    chart.removeAllSeries()
    if not hasattr(view, "axes_pair"):
        axis_x, axis_y = QBarCategoryAxis(), QValueAxis()
        small = axis_x.labelsFont()
        small.setPointSize(8)
        axis_x.setLabelsFont(small)
        axis_y.setLabelsFont(small)
        axis_y.setLabelFormat("%.0f")
        axis_y.setTickCount(4)
        chart.addAxis(axis_x, Qt.AlignmentFlag.AlignLeft if horizontal else Qt.AlignmentFlag.AlignBottom)
        chart.addAxis(axis_y, Qt.AlignmentFlag.AlignBottom if horizontal else Qt.AlignmentFlag.AlignLeft)
        view.axes_pair = (axis_x, axis_y)
    axis_x, axis_y = view.axes_pair
    axis_x.clear()
    axis_x.append(categories)
    axis_y.setRange(0, max(values) * 1.1 if values else 1)
    bars = QBarSet(title)
    bars.append(values)
    bars.setColor(color)
    series = QHorizontalBarSeries() if horizontal else QBarSeries()
    series.append(bars)
    bars.hovered.connect(lambda status, index, _set: QToolTip.showText(QCursor.pos(), f"{tips[index]}: {values[index]:,.0f}") if status else QToolTip.hideText())
    chart.addSeries(series)
    chart.setTitle(title)
    series.attachAxis(axis_x)
    series.attachAxis(axis_y)
    chart.layout().invalidate()
    chart.layout().activate()


class KpiCard(QFrame):
    def __init__(self, caption: str):
        super().__init__()
        self.setObjectName("kpi")
        self.value = QLabel("-")
        self.value.setStyleSheet("font-size:24px;font-weight:700;")
        small = QLabel(caption)
        small.setStyleSheet("color:#555;")
        layout = QVBoxLayout(self)
        layout.addWidget(self.value)
        layout.addWidget(small)

    def set(self, text: str, warning: bool = False) -> None:
        self.value.setText(text)
        self.setProperty("warning", warning)  # an orange card asks for attention
        self.style().unpolish(self)
        self.style().polish(self)


class DashboardPage(QWidget):
    order_requested = Signal(str)  # medication ID of the selected low-stock alert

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
        self.top_chart = new_chart_view()
        self.month_chart = new_chart_view()
        self.usage_chart = new_chart_view()
        for view in (self.top_chart, self.month_chart, self.usage_chart):
            self.charts.addWidget(view, 1)

        self.alerts = QTableWidget(0, 4)
        self.alerts.setHorizontalHeaderLabels(["Priority", "Type", "Medication", "Message"])
        self.alerts.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.alerts.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.alerts.setMaximumHeight(150)
        self.alerts.horizontalHeader().setStretchLastSection(True)
        self.alerts.itemSelectionChanged.connect(self.update_order_button)
        self.order_button = QPushButton("Create order for the selected alert")
        self.order_button.setProperty("primary", True)
        self.order_button.setEnabled(False)
        self.order_button.clicked.connect(self.request_order)

        section = QLabel("Alerts (advisory only: nothing is ordered or posted automatically)")
        section.setObjectName("section")
        alert_head = QHBoxLayout()
        alert_head.addWidget(section)
        alert_head.addStretch()
        alert_head.addWidget(self.order_button)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addLayout(grid)
        layout.addLayout(self.charts, 1)
        layout.addLayout(alert_head)
        layout.addWidget(self.alerts)
        self.refresh()

    def refresh(self):
        try:
            with session_scope(self.factory) as session:
                svc = DashboardService(session)
                figures = svc.key_figures(PHARMACY_ID)
                top = svc.top_by_value(PHARMACY_ID)
                monthly = svc.dispensed_by_month(PHARMACY_ID)
                usage = svc.top_usage_30d(PHARMACY_ID)
                alerts = svc.alerts(PHARMACY_ID)
        except Exception as exc:
            self.status.setText("Database unavailable")
            QMessageBox.critical(self, "Dashboard load failed", str(exc))
            return
        self.status.setText(f"Data as of {figures['as_of']}")
        self.cards["Inventory value"].set("$" + format(float(figures["inventory_value"]), ",.0f"))
        self.cards["Medications"].set(str(figures["medications"]))
        self.cards["Below reorder point"].set(str(figures["below_reorder_point"]), figures["below_reorder_point"] > 0)
        self.cards["Lots expiring in 60 days"].set(str(figures["expiring_lots"]), figures["expiring_lots"] > 0)
        self.cards["Units on order"].set(format(int(figures["units_on_order"]), ","))
        self.cards["Open purchase orders"].set(str(figures["open_orders"]))
        self.cards["Units dispensed, last 30 days"].set(format(int(figures["units_dispensed_30d"]), ","))
        fill_bar_chart(self.top_chart, "Inventory value, top 8 ($)", [n[:24] for n, _ in top], [v for _, v in top], "#0E4D5B", [f"{n} ($)" for n, _ in top], horizontal=True)
        fill_month_chart(self.month_chart, "Units dispensed per month", [m for m, _ in monthly], [u for _, u in monthly])
        fill_bar_chart(self.usage_chart, "Units dispensed, last 30 days, top 8", [n[:24] for n, _ in usage], [v for _, v in usage], "#E8590C", [f"{n} (units)" for n, _ in usage], horizontal=True)
        begin_fill(self.alerts)
        self.alerts.setRowCount(len(alerts))
        for r, a in enumerate(alerts):
            for c, v in enumerate([a.priority, a.kind, a.display_name, a.message]):
                self.alerts.setItem(r, c, cell(v))
            self.alerts.item(r, 2).setData(Qt.ItemDataRole.UserRole, a.medication_id)
        self.alerts.resizeColumnsToContents()
        self.alerts.horizontalHeader().setStretchLastSection(True)
        end_fill(self.alerts)
        self.update_order_button()

    def selected_alert(self) -> tuple[str, str] | None:
        row = self.alerts.currentRow()
        if row < 0 or self.alerts.item(row, 1) is None:
            return None
        return self.alerts.item(row, 1).text(), self.alerts.item(row, 2).data(Qt.ItemDataRole.UserRole)

    def update_order_button(self):
        selected = self.selected_alert()
        self.order_button.setEnabled(bool(selected and selected[0] == "LOW_STOCK"))

    def request_order(self):
        selected = self.selected_alert()
        if selected and selected[0] == "LOW_STOCK":
            self.order_requested.emit(selected[1])


class CatalogPage(QWidget):
    dispense_requested = Signal(str)  # medication ID
    adjust_requested = Signal(str)  # batch ID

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
        self.lots = QTableWidget(0, 8)
        self.lots.setHorizontalHeaderLabels(["Batch", "Lot", "Supplier", "Received", "Expires", "On hand", "Unit cost", "Status"])
        self.lots.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.lots.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.lots.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.lots.itemSelectionChanged.connect(self.load_ledger)
        self.ledger = QTableWidget(0, 6)
        self.ledger.setHorizontalHeaderLabels(["When", "Type", "Change", "Balance after", "Employee", "Prescription"])
        self.ledger.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.lot_title = QLabel("Lots of the selected medication")
        self.lot_title.setObjectName("section")
        self.tabs = QTabWidget()
        self.tabs.addTab(self.lots, "Lots")
        self.tabs.addTab(self.ledger, "Ledger of the selected lot")

        top = QHBoxLayout()
        top.addWidget(title_label("Medications"))
        top.addStretch()
        top.addWidget(self.search, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.status)
        layout.addWidget(self.medications, 3)
        layout.addWidget(self.lot_title)
        layout.addWidget(self.tabs, 2)
        actions = QHBoxLayout()
        self.to_dispense = QPushButton("Dispense this medication")
        self.to_adjust = QPushButton("Adjust the selected lot")
        for b in (self.to_dispense, self.to_adjust):
            b.setProperty("secondary", True)
            b.setEnabled(False)
            actions.addWidget(b)
        actions.addStretch()
        self.to_dispense.clicked.connect(lambda: self.dispense_requested.emit(self.current_medication))
        self.to_adjust.clicked.connect(lambda: self.adjust_requested.emit(self.lots.item(self.lots.currentRow(), 0).text()))
        self.lots.itemSelectionChanged.connect(lambda: self.to_adjust.setEnabled(self.lots.currentRow() >= 0))
        layout.addLayout(actions)
        self.current_medication = ""
        self.rows: dict[str, dict] = {}
        self.load_medications()

    def load_medications(self):
        try:
            with session_scope(self.factory) as session:
                rows = CatalogService(session).medications(PHARMACY_ID, self.search.text())
        except Exception as exc:
            self.status.setText("Database unavailable")
            QMessageBox.critical(self, "Catalog load failed", str(exc))
            return
        self.rows = {r["MedicationID"]: r for r in rows}
        begin_fill(self.medications)
        self.medications.setRowCount(len(rows))
        for r, row in enumerate(rows):
            package = f"{row['PackageSize']} {row['InventoryUOM'].lower()}"
            for c, v in enumerate([row["MedicationID"], row["DisplayName"], row["Manufacturer"], row["DosageForm"], package,
                                   int(row["QuantityOnHand"]), int(row["UsableQuantity"]), int(row["ReorderPoint"])]):
                self.medications.setItem(r, c, cell(v))
        self.medications.resizeColumnsToContents()
        end_fill(self.medications)
        self.status.setText(f"{len(rows)} medication(s). Click a column title to sort.")
        self.lots.setRowCount(0)
        self.ledger.setRowCount(0)
        if rows:
            self.medications.selectRow(0)
            self.load_lots()  # the selection may not change, so load the lots explicitly

    def selected_medication(self) -> dict | None:
        selected = self.medications.selectionModel().selectedRows()
        if not selected:
            return None
        return self.rows.get(self.medications.item(selected[0].row(), 0).text())

    def load_lots(self):
        row = self.selected_medication()
        if row is None:
            return
        self.current_medication = row["MedicationID"]
        self.to_dispense.setEnabled(True)
        self.to_adjust.setEnabled(False)
        try:
            with session_scope(self.factory) as session:
                lots = CatalogService(session).lots(PHARMACY_ID, row["MedicationID"])
        except Exception as exc:
            QMessageBox.critical(self, "Lot load failed", str(exc))
            return
        self.lot_title.setText(f"Lots of {row['DisplayName']} ({len(lots)}). Select a lot to see its ledger.")
        begin_fill(self.lots)
        self.lots.setRowCount(len(lots))
        colors = {"USABLE": "#1E7F5C", "EXPIRED": "#B23A48", "EMPTY": "#7A8A90"}
        for r, lot in enumerate(lots):
            for c, v in enumerate([lot["BatchID"], lot["LotNumber"], lot["Supplier"], lot["DateReceived"], lot["ExpirationDate"],
                                   int(lot["QuantityOnHand"])]):
                self.lots.setItem(r, c, cell(v))
            self.lots.setItem(r, 6, cell(lot["UnitCost"], "cost"))
            self.lots.setItem(r, 7, cell(lot["Status"]))
            self.lots.item(r, 7).setForeground(QBrush(QColor(colors[lot["Status"]])))
        self.lots.resizeColumnsToContents()
        end_fill(self.lots)
        self.ledger.setRowCount(0)

    def load_ledger(self):
        row = self.lots.currentRow()
        if row < 0 or self.lots.item(row, 0) is None:
            return
        batch = self.lots.item(row, 0).text()
        try:
            with session_scope(self.factory) as session:
                moves = CatalogService(session).lot_ledger(batch)
        except Exception as exc:
            QMessageBox.critical(self, "Ledger load failed", str(exc))
            return
        begin_fill(self.ledger)
        self.ledger.setRowCount(len(moves))
        for r, m in enumerate(moves):
            for c, v in enumerate([m["TransactionTimestamp"], m["TransactionType"], int(m["QuantityChange"]), int(m["BalanceAfter"]),
                                   m["EmployeeID"], m["RxNumber"] or ""]):
                self.ledger.setItem(r, c, cell(v))
            self.ledger.item(r, 2).setForeground(QBrush(QColor("#1E7F5C" if m["QuantityChange"] > 0 else "#B23A48")))
        self.ledger.resizeColumnsToContents()
        end_fill(self.ledger)
        self.tabs.setTabText(1, f"Ledger of lot {batch} ({len(moves)} movements)")
