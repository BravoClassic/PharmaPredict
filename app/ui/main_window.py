"""Minimal Phase III desktop UI wired to live MySQL services."""
from __future__ import annotations

import csv
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QApplication, QListWidget, QMainWindow, QMessageBox, QPushButton, QSpinBox, QStackedWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget
)

from app.adjustments import AdjustmentService
from app.db import run_with_retry, session_scope
from app.repositories import InventoryRepository
from app.reporting import ReportingService
from app.services import InsufficientStockError, InventoryService
from app.catalog import ReportExtras
from app.ui.dashboard import CatalogPage, DashboardPage
from app.ui.help import decorate
from app.ui.theme import STYLE
from app.ui.expiry import ExpiryPage
from app.ui.orders import OrdersPage
from app.ui.pickers import attach_all
from app.ui.procurement import ProcurementPage
from app.ui.widgets import begin_fill, cell, end_fill

PHARMACY_ID = "LOC001"


class InventoryPage(QWidget):
    def __init__(self, factory):
        super().__init__()
        self.factory = factory
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Medication","Name","On hand","Reorder point","Value","Earliest expiry"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.status = QLabel()
        btn = QPushButton("Refresh")
        btn.clicked.connect(self.refresh)

        top = QHBoxLayout()
        title = QLabel("Inventory")
        title.setStyleSheet("font-size:22px;font-weight:600;")
        top.addWidget(title); top.addStretch(); top.addWidget(btn)

        layout = QVBoxLayout(self)
        layout.addLayout(top); layout.addWidget(self.status); layout.addWidget(self.table)
        self.refresh()

    def refresh(self):
        try:
            with session_scope(self.factory) as session:
                rows = InventoryRepository(session).inventory_summary(PHARMACY_ID)
            begin_fill(self.table)
            self.table.setRowCount(len(rows))
            for r, row in enumerate(rows):
                vals = [
                    row.medication_id,row.display_name,int(row.quantity_on_hand),int(row.reorder_point),
                    row.inventory_value,row.earliest_active_expiration or ""
                ]
                for c,v in enumerate(vals):
                    self.table.setItem(r,c,cell(v,"money" if c==4 else None))
                if row.quantity_on_hand <= row.reorder_point:
                    for c in range(len(vals)):
                        self.table.item(r,c).setBackground(QBrush(QColor("#FFE9D6")))
                        self.table.item(r,c).setToolTip("At or below the reorder point")
            self.table.resizeColumnsToContents()
            end_fill(self.table)
            self.status.setText(f"{len(rows)} medication records. Click a column title to sort.")
        except Exception as exc:
            self.status.setText("Database unavailable")
            QMessageBox.critical(self,"Inventory load failed",str(exc))


class DispensePage(QWidget):
    def __init__(self, factory, on_success):
        super().__init__()
        self.factory=factory
        self.on_success=on_success
        self.medication=QLineEdit()
        self.quantity=QSpinBox(); self.quantity.setRange(1,100000)
        self.rx=QLineEdit()
        self.employee=QLineEdit("EMP003")
        self.table=QTableWidget(0,5)
        self.table.setHorizontalHeaderLabels(["Batch","Lot","Expiry","Available","FEFO rank"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        form=QFormLayout()
        form.addRow("Medication ID",self.medication)
        form.addRow("Quantity",self.quantity)
        form.addRow("Rx number",self.rx)
        form.addRow("Employee ID",self.employee)

        preview=QPushButton("Show FEFO")
        preview.clicked.connect(self.load_fefo)
        submit=QPushButton("Confirm && dispense")
        submit.clicked.connect(self.submit)

        buttons=QHBoxLayout()
        buttons.addWidget(preview); buttons.addWidget(submit); buttons.addStretch()

        layout=QVBoxLayout(self)
        title=QLabel("Dispense")
        title.setStyleSheet("font-size:22px;font-weight:600;")
        layout.addWidget(title); layout.addLayout(form); layout.addLayout(buttons); layout.addWidget(self.table)

    def load_fefo(self):
        mid=self.medication.text().strip()
        if not mid:
            QMessageBox.warning(self,"Missing medication","Enter a medication ID.")
            return
        try:
            with session_scope(self.factory) as session:
                rows=InventoryService(session).fefo_batches(PHARMACY_ID,mid)
            begin_fill(self.table)
            self.table.setRowCount(len(rows))
            for r,row in enumerate(rows):
                for c,v in enumerate([row.batch_id,row.lot_number,row.expiration_date,int(row.quantity_on_hand),r+1]):
                    self.table.setItem(r,c,cell(v))
            self.table.resizeColumnsToContents()
            end_fill(self.table)
        except Exception as exc:
            QMessageBox.critical(self,"FEFO lookup failed",str(exc))

    def submit(self):
        mid=self.medication.text().strip()
        rx=self.rx.text().strip()
        employee=self.employee.text().strip()
        qty=self.quantity.value()
        if not mid or not rx or not employee:
            QMessageBox.warning(self,"Missing fields","Medication, Rx number and employee are required.")
            return
        answer=QMessageBox.question(
            self,"Confirm dispense",
            f"Dispense {qty} unit(s) of {mid} for Rx {rx} using FEFO?",
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            def work(session):
                return InventoryService(session).dispense(
                    pharmacy_id=PHARMACY_ID,medication_id=mid,quantity=qty,
                    rx_number=rx,employee_id=employee
                )
            results=run_with_retry(self.factory,work)
            QMessageBox.information(
                self,"Dispense posted",
                "Posted successfully across: "+", ".join(r.batch_id for r in results)
            )
            self.rx.clear()
            self.load_fefo()
            self.on_success()
        except InsufficientStockError as exc:
            QMessageBox.warning(self,"Insufficient stock",str(exc))
        except Exception as exc:
            QMessageBox.critical(self,"Dispense failed",str(exc))


class AdjustmentPage(QWidget):
    def __init__(self,factory,on_success):
        super().__init__()
        self.factory=factory; self.on_success=on_success
        self.batch=QLineEdit()
        self.delta=QSpinBox(); self.delta.setRange(-100000,100000); self.delta.setValue(1)
        self.employee=QLineEdit("EMP002")
        form=QFormLayout()
        form.addRow("Batch ID",self.batch)
        form.addRow("Quantity change",self.delta)
        form.addRow("Employee ID",self.employee)
        submit=QPushButton("Confirm adjustment")
        submit.clicked.connect(self.submit)
        layout=QVBoxLayout(self)
        title=QLabel("Inventory adjustment"); title.setStyleSheet("font-size:22px;font-weight:600;")
        layout.addWidget(title); layout.addLayout(form); layout.addWidget(submit); layout.addStretch()

    def submit(self):
        batch=self.batch.text().strip()
        delta=self.delta.value()
        employee=self.employee.text().strip()
        if not batch or not employee or delta==0:
            QMessageBox.warning(self,"Invalid input","Batch, employee and a non-zero adjustment are required.")
            return
        answer=QMessageBox.question(
            self,"Confirm adjustment",
            f"Post adjustment of {delta:+d} unit(s) to {batch}?",
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            result=run_with_retry(
                self.factory,
                lambda session: AdjustmentService(session).adjust(
                    batch_id=batch,quantity_delta=delta,employee_id=employee
                )
            )
            QMessageBox.information(
                self,"Adjustment posted",
                f"New batch balance: {result.resulting_balance}"
            )
            self.on_success()
        except Exception as exc:
            QMessageBox.critical(self,"Adjustment failed",str(exc))


class ReportsPage(QWidget):
    def __init__(self,factory):
        super().__init__()
        self.factory=factory
        self.current_headers=[]
        self.current_rows=[]
        self.table=QTableWidget()
        self.filter=QLineEdit()
        self.filter.setPlaceholderText("Filter rows")
        self.filter.textChanged.connect(self.apply_filter)

        low=QPushButton("Low stock / reorder")
        low.clicked.connect(self.low_stock)
        exp=QPushButton("Expiring ≤60 days")
        exp.clicked.connect(self.expiring)
        val=QPushButton("Inventory valuation")
        val.clicked.connect(self.valuation)
        hist=QPushButton("Transaction history")
        hist.clicked.connect(self.history)
        orders=QPushButton("Order status")
        orders.clicked.connect(self.orders)
        turn=QPushButton("Turnover")
        turn.clicked.connect(self.turnover)
        export=QPushButton("Export CSV")
        export.setProperty("secondary",True)
        export.clicked.connect(self.export_csv)

        buttons=QHBoxLayout()
        for b in [low,exp,val,hist,orders,turn,export]:
            buttons.addWidget(b)
        buttons.addStretch()
        buttons.addWidget(self.filter)

        layout=QVBoxLayout(self)
        title=QLabel("Reports"); title.setStyleSheet("font-size:22px;font-weight:600;")
        layout.addWidget(title); layout.addLayout(buttons); layout.addWidget(self.table)

    def show_rows(self,headers,rows):
        self.current_headers=headers
        self.current_rows=rows
        begin_fill(self.table)
        self.table.clear()
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(rows))
        for r,row in enumerate(rows):
            for c,key in enumerate(headers):
                self.table.setItem(r,c,cell(row.get(key,"")))
        self.table.resizeColumnsToContents()
        end_fill(self.table)
        self.apply_filter()

    def apply_filter(self):
        needle=self.filter.text().strip().lower()
        for r in range(self.table.rowCount()):
            text=" ".join((self.table.item(r,c).text() if self.table.item(r,c) else "") for c in range(self.table.columnCount())).lower()
            self.table.setRowHidden(r,bool(needle) and needle not in text)

    def low_stock(self):
        try:
            with session_scope(self.factory) as session:
                recs=ReportingService(session).reorder_recommendations(PHARMACY_ID)
            rows=[{
                "Medication":r.medication_id,"Name":r.display_name,"OnHand":r.quantity_on_hand,
                "ReorderPoint":r.reorder_point,"OnOrder":r.units_on_order,
                "SuggestedPackages":r.suggested_packages,"SuggestedUnits":r.suggested_units
            } for r in recs]
            headers=["Medication","Name","OnHand","ReorderPoint","OnOrder","SuggestedPackages","SuggestedUnits"]
            self.show_rows(headers,rows)
        except Exception as exc:
            QMessageBox.critical(self,"Report failed",str(exc))

    def expiring(self):
        try:
            with session_scope(self.factory) as session:
                rows=ReportingService(session).expiring_batches(PHARMACY_ID,60)
            self.show_rows(
                ["BatchID","MedicationID","DisplayName","LotNumber","ExpirationDate","QuantityOnHand","DaysToExpiry"],
                rows
            )
        except Exception as exc:
            QMessageBox.critical(self,"Report failed",str(exc))

    def valuation(self):
        try:
            with session_scope(self.factory) as session:
                rows=ReportingService(session).valuation_report(PHARMACY_ID)
            self.show_rows(
                ["MedicationID","DisplayName","QuantityOnHand","InventoryValue","EarliestActiveExpiration"],
                rows
            )
        except Exception as exc:
            QMessageBox.critical(self,"Report failed",str(exc))

    def history(self):
        try:
            with session_scope(self.factory) as session:
                rows=ReportingService(session).transaction_history(PHARMACY_ID,limit=200)
            self.show_rows(
                ["TransactionID","MedicationID","DisplayName","BatchID","LotNumber",
                 "TransactionType","QuantityChange","TransactionTimestamp","RxNumber","EmployeeID"],
                rows
            )
        except Exception as exc:
            QMessageBox.critical(self,"Report failed",str(exc))

    def orders(self):
        try:
            with session_scope(self.factory) as session:
                rows=ReportExtras(session).purchase_orders(PHARMACY_ID)
            self.show_rows(["PurchaseOrderID","SupplierID","OrderDate","ExpectedDate","LineCount","PackagesOrdered",
                            "PackagesReceived","PackagesOutstanding","POStatus"],rows)
        except Exception as exc:
            QMessageBox.critical(self,"Report failed",str(exc))

    def turnover(self):
        try:
            with session_scope(self.factory) as session:
                rows=ReportExtras(session).turnover(PHARMACY_ID)
            self.show_rows(["MedicationID","DisplayName","InventoryValue","UnitsDispensed30d","DaysOfSupply","AnnualizedTurnover"],rows)
        except Exception as exc:
            QMessageBox.critical(self,"Report failed",str(exc))

    def export_csv(self):
        if not self.current_headers:
            return
        path,_=QFileDialog.getSaveFileName(self,"Export report","pharmapredict_report.csv","CSV Files (*.csv)")
        if not path:
            return
        with open(Path(path),"w",newline="",encoding="utf-8") as fh:
            writer=csv.DictWriter(fh,fieldnames=self.current_headers)
            writer.writeheader()
            for row in self.current_rows:
                writer.writerow({k:row.get(k,"") for k in self.current_headers})
        QMessageBox.information(self,"Export complete",f"Saved {path}")


class MainWindow(QMainWindow):
    SCREENS = ["Dashboard","Inventory","Medications","Dispense","Adjustment","Purchasing & Receiving","Orders","Expiry","Reports"]
    ICONS = ["📊","📦","💊","🧾","✏️","🛒","📋","⏳","📈"]

    def __init__(self,factory):
        super().__init__()
        self.factory=factory
        self.setWindowTitle("PharmaPredict")
        self.resize(1200,780)

        self.nav=QListWidget()
        self.nav.addItems([f"{i}  {n}" for i,n in zip(self.ICONS,self.SCREENS)])
        self.nav.setFixedWidth(230)

        self.stack=QStackedWidget()
        self.inventory=InventoryPage(factory)
        self.dashboard=DashboardPage(factory)
        self.catalog=CatalogPage(factory)

        def refresh_all():
            self.inventory.refresh(); self.dashboard.refresh(); self.catalog.load_medications()
            self.orders.refresh(); self.expiry.refresh(); self.refresh_pickers(); self.update_status()

        self.dispense=DispensePage(factory,refresh_all)
        self.adjust=AdjustmentPage(factory,refresh_all)
        self.procurement=ProcurementPage(factory,refresh_all)
        self.orders=OrdersPage(factory)
        self.expiry=ExpiryPage(factory,refresh_all)
        self.reports=ReportsPage(factory)
        for page in [self.dashboard,self.inventory,self.catalog,self.dispense,self.adjust,self.procurement,self.orders,self.expiry,self.reports]:
            self.stack.addWidget(page)

        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

        root=QWidget()
        layout=QHBoxLayout(root)
        layout.addWidget(self.nav); layout.addWidget(self.stack,1)
        self.setCentralWidget(root)
        app=QApplication.instance()
        if app is not None:
            app.setStyleSheet(STYLE)
        decorate(self)
        self.catalog.dispense_requested.connect(self.send_to_dispense)
        self.catalog.adjust_requested.connect(self.send_to_adjust)
        self.dashboard.order_requested.connect(self.send_to_order)
        self.orders.receive_requested.connect(self.send_to_receipt)
        self.orders.new_order_requested.connect(lambda: self.nav.setCurrentRow(self.SCREENS.index("Purchasing & Receiving")))

        self.connection=QLabel()
        self.statusBar().addPermanentWidget(self.connection)
        self.build_menu()
        self.refresh_pickers()
        self.update_status()

    # ---- movement between screens
    def go(self,name):
        self.nav.setCurrentRow(self.SCREENS.index(name))

    def send_to_dispense(self,medication_id):
        self.dispense.medication.setText(medication_id)
        self.dispense.load_fefo()
        self.go("Dispense")

    def send_to_adjust(self,batch_id):
        self.adjust.batch.setText(batch_id)
        self.go("Adjustment")

    def send_to_order(self,medication_id):
        from app.catalog import OrderDraftService
        try:
            with session_scope(self.factory) as session:
                draft=OrderDraftService(session).draft(PHARMACY_ID,medication_id)
        except Exception as exc:
            QMessageBox.critical(self,"Order proposal failed",str(exc))
            return
        self.procurement.prefill_order(draft)
        self.go("Purchasing & Receiving")
        self.statusBar().showMessage(f"Proposed order for {medication_id}: {draft['packages']} package(s). Review the fields and press Confirm & create PO.",15000)

    def send_to_receipt(self,order_id,line_id,packages):
        self.procurement.prefill_receipt(order_id,line_id,packages)
        self.go("Purchasing & Receiving")
        self.statusBar().showMessage(f"Receiving line {line_id} of {order_id}. Enter the lot number and expiration date, then press Confirm & receive.",15000)

    # ---- helpers
    def refresh_pickers(self):
        try:
            attach_all(self,self.factory)
        except Exception:
            pass  # the screens still work without auto-complete

    def update_status(self):
        try:
            with session_scope(self.factory) as session:
                as_of=session.execute(__import__("sqlalchemy").text("SELECT AsOfTimestamp FROM vw_reference_clock")).scalar()
                url=session.get_bind().url
            self.connection.setText(f"Connected to {url.database} at {url.host}:{url.port}  |  data as of {as_of}")
        except Exception:
            self.connection.setText("Database unavailable")

    def build_menu(self):
        for i,name in enumerate(self.SCREENS):
            QShortcut(QKeySequence(f"Ctrl+{i+1}"),self,activated=lambda i=i: self.nav.setCurrentRow(i))
        help_menu=self.menuBar().addMenu("Help")
        guide=help_menu.addAction("User guide")
        guide.triggered.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[2]/"docs"/"USER_GUIDE.md"))))
        keys=help_menu.addAction("Keyboard shortcuts")
        keys.triggered.connect(lambda: QMessageBox.information(self,"Keyboard shortcuts","\n".join(f"Ctrl+{i+1}   {n}" for i,n in enumerate(self.SCREENS))))
        forecast_menu=self.menuBar().addMenu("Analytics")
        forecast=forecast_menu.addAction("Advanced demand forecasting")
        forecast.triggered.connect(self.open_forecasting)
        about=help_menu.addAction("About PharmaPredict")
        about.triggered.connect(lambda: QMessageBox.information(self,"About PharmaPredict","PharmaPredict: a perpetual pharmacy inventory prototype.\nCISC 520, Mercy University.\nDaniel Cardona Velasquez and Dare Akinpelu.\n\n"+self.connection.text()))

    def open_forecasting(self):
        from app.ui.forecasting import ForecastDialog
        dialog=ForecastDialog(self.factory,self)
        dialog.exec()
