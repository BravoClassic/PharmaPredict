"""Minimal purchase-order and receiving screens for the Phase III demo."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from PySide6.QtWidgets import (
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QSpinBox, QVBoxLayout, QWidget
)

from app.db import run_with_retry
from app.ui.widgets import date_edit
from app.purchasing import (
    PurchaseOrderLineInput, PurchaseOrderService, ReceiptLineInput
)

PHARMACY_ID = "LOC001"


def _date(text: str, field: str) -> date:
    try:
        return date.fromisoformat(text.strip())
    except ValueError as exc:
        raise ValueError(f"{field} must use YYYY-MM-DD") from exc


class ProcurementPage(QWidget):
    def __init__(self, factory, on_inventory_change):
        super().__init__()
        self.factory=factory
        self.on_inventory_change=on_inventory_change

        title=QLabel("Purchasing & receiving")
        title.setStyleSheet("font-size:22px;font-weight:600;")

        self.supplier=QLineEdit("SUP001")
        self.employee=QLineEdit("EMP002")
        self.medication=QLineEdit()
        self.packages=QSpinBox(); self.packages.setRange(1,10000)
        self.unit_cost=QLineEdit("1.00")
        self.order_date=date_edit("2016-11-07")
        self.expected_date=date_edit("2016-11-10")
        self.last_po=QLabel("")

        po_form=QFormLayout()
        po_form.addRow("Supplier ID",self.supplier)
        po_form.addRow("Ordering employee",self.employee)
        po_form.addRow("Medication ID",self.medication)
        po_form.addRow("Packages ordered",self.packages)
        po_form.addRow("Unit cost",self.unit_cost)
        po_form.addRow("Order date",self.order_date)
        po_form.addRow("Expected date",self.expected_date)

        create=QPushButton("Confirm && create PO")
        create.clicked.connect(self.create_po)

        self.receive_po=QLineEdit()
        self.po_item=QLineEdit()
        self.receive_employee=QLineEdit("EMP002")
        self.receipt_date=date_edit("2016-11-07")
        self.receive_packages=QSpinBox(); self.receive_packages.setRange(1,10000)
        self.lot=QLineEdit()
        self.expiry=date_edit("2017-12-31")

        receipt_form=QFormLayout()
        receipt_form.addRow("Purchase Order ID",self.receive_po)
        receipt_form.addRow("PO Item ID",self.po_item)
        receipt_form.addRow("Receiving employee",self.receive_employee)
        receipt_form.addRow("Packages received",self.receive_packages)
        receipt_form.addRow("Lot number",self.lot)
        receipt_form.addRow("Receipt date",self.receipt_date)
        receipt_form.addRow("Expiration date",self.expiry)

        receive=QPushButton("Confirm && receive")
        receive.clicked.connect(self.receive)

        layout=QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(QLabel("Create a one-line purchase order"))
        layout.addLayout(po_form)
        layout.addWidget(create)
        layout.addWidget(self.last_po)
        layout.addSpacing(18)
        layout.addWidget(QLabel("Receive against an existing purchase-order line"))
        layout.addLayout(receipt_form)
        layout.addWidget(receive)
        layout.addStretch()

    def prefill_order(self, draft: dict) -> None:
        """Fill the order form from a proposal (for example from a low-stock alert). Nothing is created until the user confirms."""
        from PySide6.QtCore import QDate
        self.medication.setText(draft["medication_id"])
        self.supplier.setText(draft["supplier_id"])
        self.packages.setValue(int(draft["packages"]))
        self.unit_cost.setText(str(draft["unit_cost"]))
        self.order_date.setDate(QDate(draft["order_date"].year, draft["order_date"].month, draft["order_date"].day))
        self.expected_date.setDate(QDate(draft["expected_date"].year, draft["expected_date"].month, draft["expected_date"].day))

    def prefill_receipt(self, purchase_order_id: str, po_item_id: str, packages: int) -> None:
        self.receive_po.setText(purchase_order_id)
        self.po_item.setText(po_item_id)
        self.receive_packages.setValue(max(int(packages), 1))

    def create_po(self):
        try:
            cost=Decimal(self.unit_cost.text().strip())
            ordered=_date(self.order_date.text(),"Order date")
            expected=_date(self.expected_date.text(),"Expected date")
            mid=self.medication.text().strip()
            supplier=self.supplier.text().strip()
            employee=self.employee.text().strip()
            if not mid or not supplier or not employee:
                raise ValueError("supplier, employee and medication are required")
        except (ValueError,InvalidOperation) as exc:
            QMessageBox.warning(self,"Invalid purchase order",str(exc))
            return

        answer=QMessageBox.question(
            self,"Confirm purchase order",
            f"Create PO for {self.packages.value()} package(s) of {mid}?",
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        def work(session):
            svc=PurchaseOrderService(session)
            po_id=svc.create_purchase_order(
                supplier_id=supplier,pharmacy_id=PHARMACY_ID,employee_id=employee,
                order_date=ordered,expected_date=expected,
                lines=[PurchaseOrderLineInput(mid,self.packages.value(),cost)]
            )
            lines=svc.outstanding_lines(po_id)
            return po_id,lines

        try:
            po_id,lines=run_with_retry(self.factory,work)
            po_item=lines[0]["POItemID"] if lines else ""
            self.last_po.setText(f"Created {po_id}; line {po_item}")
            self.receive_po.setText(po_id)
            self.po_item.setText(po_item)
            QMessageBox.information(self,"Purchase order created",self.last_po.text())
        except Exception as exc:
            QMessageBox.critical(self,"PO creation failed",str(exc))

    def receive(self):
        try:
            received=_date(self.receipt_date.text(),"Receipt date")
            expiry=_date(self.expiry.text(),"Expiration date")
            po_id=self.receive_po.text().strip()
            po_item=self.po_item.text().strip()
            employee=self.receive_employee.text().strip()
            lot=self.lot.text().strip()
            if not po_id or not po_item or not employee or not lot:
                raise ValueError("PO, PO item, employee and lot number are required")
        except ValueError as exc:
            QMessageBox.warning(self,"Invalid receipt",str(exc))
            return

        answer=QMessageBox.question(
            self,"Confirm receipt",
            f"Receive {self.receive_packages.value()} package(s) for {po_item} as lot {lot}?",
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            results=run_with_retry(
                self.factory,
                lambda session: PurchaseOrderService(session).receive_purchase_order(
                    purchase_order_id=po_id,employee_id=employee,
                    receipt_timestamp=datetime.combine(received,datetime.min.time()),
                    lines=[ReceiptLineInput(
                        po_item_id=po_item,packages_received=self.receive_packages.value(),
                        lot_number=lot,expiration_date=expiry
                    )]
                )
            )
            result=results[0]
            QMessageBox.information(
                self,"Receipt posted",
                f"Created receipt {result.receipt_id} and batch {result.batch_id}."
            )
            self.on_inventory_change()
        except Exception as exc:
            QMessageBox.critical(self,"Receiving failed",str(exc))
