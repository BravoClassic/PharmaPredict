"""Read-only forecasting dialog; training runs off the GUI thread."""
from __future__ import annotations

import csv
from PySide6.QtCore import QObject, QThread, Signal, Slot, Qt
from PySide6.QtCharts import QChart, QChartView, QBarSeries, QBarSet, QBarCategoryAxis, QValueAxis
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QTableWidget, QFileDialog, QMessageBox, QTabWidget, QWidget)
from app.ui.widgets import cell, begin_fill, end_fill


class ForecastWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)
    done = Signal()

    def __init__(self, factory):
        super().__init__()
        self.factory = factory

    @Slot()
    def run(self):
        try:
            from app.forecasting import forecast_from_database
            self.finished.emit(forecast_from_database(self.factory))
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            self.done.emit()


class ForecastDialog(QDialog):
    def __init__(self, factory, parent=None):
        super().__init__(parent)
        self.factory = factory
        self.result = None
        self.thread = None
        self.setWindowTitle("PharmaPredict | Demand intelligence")
        self.resize(1000, 700)
        title = QLabel("Predictive inventory analytics")
        title.setStyleSheet("font-size: 24px; font-weight: 700;")
        self.status = QLabel("Train models using complete historical dispensing days. No inventory is modified.")
        self.status.setWordWrap(True)
        self.train = QPushButton("Train / refresh forecasts")
        self.train.clicked.connect(self.start_training)
        self.export = QPushButton("Export forecast CSV")
        self.export.setEnabled(False)
        self.export.clicked.connect(self.export_csv)
        self.med = QComboBox()
        self.med.currentIndexChanged.connect(self.render)
        self.horizon = QComboBox()
        for h in (7, 14, 30):
            self.horizon.addItem(f"{h} days", h)
        self.horizon.currentIndexChanged.connect(self.render)
        controls = QHBoxLayout()
        for w in (self.train, self.med, self.horizon, self.export):
            controls.addWidget(w)
        self.summary = QLabel("No forecast generated.")
        self.summary.setWordWrap(True)
        self.chart = QChartView(QChart())
        self.chart.setMinimumHeight(240)
        self.forecasts = QTableWidget()
        self.metrics = QTableWidget()
        tabs = QTabWidget()
        tabs.addTab(self.forecasts, "All medication forecasts")
        tabs.addTab(self.metrics, "Held-out model metrics")
        layout = QVBoxLayout(self)
        for w in (title, self.status):
            layout.addWidget(w)
        layout.addLayout(controls)
        layout.addWidget(self.summary)
        layout.addWidget(self.chart, 1)
        layout.addWidget(tabs, 2)
        warning = QLabel("Advisory only. Risk is a qualitative demand/usable-stock comparison, not a probability. "
                         "Reorder quantities assume outstanding orders arrive; future expiry and lead-time uncertainty are not modeled. "
                         "Synthetic historical dispensing is not necessarily unconstrained demand.")
        warning.setWordWrap(True)
        layout.addWidget(warning)

    def start_training(self):
        if self.thread is not None:
            return
        self.result = None
        self.export.setEnabled(False)
        self.forecasts.clearContents()
        self.forecasts.setRowCount(0)
        self.metrics.clearContents()
        self.metrics.setRowCount(0)
        self.chart.setChart(QChart())
        self.summary.setText("Training in progress.")
        self.train.setEnabled(False)
        self.status.setText("Reading MySQL and training candidate models. The application remains responsive.")
        self.thread = QThread(self)
        self.worker = ForecastWorker(self.factory)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.finished.connect(self.show_result)
        self.worker.failed.connect(self.show_error)
        self.worker.done.connect(self.thread.quit)
        self.worker.done.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.training_done)
        self.thread.start()

    @Slot()
    def training_done(self):
        self.thread.deleteLater()
        self.thread = None
        self.worker = None
        self.train.setEnabled(True)

    @Slot(str)
    def show_error(self, message):
        self.status.setText("Forecast failed: " + message)
        self.summary.setText("No valid forecast available.")

    @Slot(object)
    def show_result(self, result):
        self.result = result
        skipped = ", ".join(result["unavailable_models"]) or "none"
        self.status.setText(f"Complete history: {result['start']} to {result['as_of']} | "
                            f"Stock snapshot: {result['stock_as_of']} | {result['medications']} medications | "
                            f"Unavailable optional models: {skipped}")
        self.med.blockSignals(True)
        self.med.clear()
        for row in result["forecasts"]:
            if row["horizon"] == 7:
                self.med.addItem(f"{row['medication_id']} | {row['name']}", row["medication_id"])
        self.med.blockSignals(False)
        self.export.setEnabled(True)
        self.render()

    def fill(self, table, headers, rows):
        begin_fill(table)
        table.clear()
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                table.setItem(i, j, cell(v))
        table.resizeColumnsToContents()
        end_fill(table)

    def render(self, *_):
        if not self.result or self.med.currentData() is None:
            return
        h = self.horizon.currentData()
        rows = [r for r in self.result["forecasts"] if r["horizon"] == h]
        row = next(r for r in rows if r["medication_id"] == self.med.currentData())
        e = self.result["evaluation"][str(h)]
        self.summary.setText(f"{row['name']} | {h}-day forecast: {row['prediction']:,.0f} units "
            f"(empirical 80% interval: {row['lower']:,.0f}–{row['upper']:,.0f}) | "
            f"Usable: {row['usable']:,} | On order: {row['on_order']:,} | "
            f"Risk: {row['risk']} | Suggested packages: {row['reorder_packages']:,} | Model: {row['model']}")
        chart = QChart()
        chart.setTitle("Horizon demand estimate versus usable inventory (units)")
        bars = QBarSet("Units")
        values = [row[k] for k in ("baseline","lower","prediction","upper","usable")]
        bars.append(values)
        series = QBarSeries()
        series.append(bars)
        chart.addSeries(series)
        axis = QBarCategoryAxis()
        axis.append(["Baseline","Lower","Forecast","Upper","Usable stock"])
        chart.addAxis(axis, Qt.AlignmentFlag.AlignBottom)
        y = QValueAxis()
        y.setRange(0, max(1, max(values) * 1.15))
        chart.addAxis(y, Qt.AlignmentFlag.AlignLeft)
        series.attachAxis(axis)
        series.attachAxis(y)
        chart.legend().hide()
        old = self.chart.chart()
        self.chart.setChart(chart)
        old.deleteLater()
        keys = ["medication_id","name","prediction","lower","upper","usable","on_order","risk","reorder_packages","model"]
        self.fill(self.forecasts, ["ID","Medication","Forecast","Lower","Upper","Usable","On order","Risk","Packages","Model"],
                  [[r[k] for k in keys] for r in rows])
        self.fill(self.metrics, ["Model","Selected on validation","Test WAPE","Test MAE","Test RMSE","Test samples","Interval coverage"],
                  [[n, "Yes" if n == e["selected"] else "No", "N/A" if m["wape"] is None else f"{m['wape']:.2%}",
                    m["mae"], m["rmse"], m["n"], f"{e['interval_coverage']:.1%}" if n == e["selected"] else "—"]
                   for n, m in e["models"].items()])

    def export_csv(self):
        if not self.result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export forecasts", "demand_forecasts.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            rows = self.result["forecasts"]
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=["as_of","stock_as_of", *rows[0].keys()])
                writer.writeheader()
                writer.writerows({"as_of": self.result["as_of"], "stock_as_of": self.result["stock_as_of"], **r} for r in rows)
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))

    def reject(self):
        if self.thread is not None:
            self.status.setText("Training is still running. Close after it finishes.")
            return
        super().reject()

    def closeEvent(self, event):
        if self.thread is not None:
            event.ignore()
            self.status.setText("Training is still running. Close after it finishes.")
        else:
            super().closeEvent(event)
