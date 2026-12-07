"""Help for the desktop application: a short hint under each title and tooltips on every control.

The hints and tooltips are added from outside the screens, so the screens keep their own code. Hover any control for an
explanation; the same text shows in the status bar at the bottom of the window.
"""
from __future__ import annotations

from app.ui.widgets import fit_columns
from PySide6.QtWidgets import QAbstractItemView, QLabel, QPushButton, QTableWidget, QVBoxLayout

NAV = {
    "Dashboard": ("Key figures, two charts and the alerts of the pharmacy.", "A quick view of the state of the pharmacy. It only reads data."),
    "Inventory": ("Stock of every medication.", "How much of each medication is on hand, its value and when the first lot expires. Rows in orange are at or below their reorder point."),
    "Medications": ("Catalog and lots.", "Search a medication and see its lots. From here you can send a medication to Dispense or a lot to Adjustment."),
    "Dispense": ("Give out medication by prescription.", "Dispenses a quantity from the lots that expire first (FEFO). It asks for confirmation before posting."),
    "Adjustment": ("Correct the stock of one lot.", "Posts a signed change to one lot (count difference, damage). The ledger is never edited: a correction is a new movement."),
    "Purchasing & Receiving": ("Order and receive stock.", "Create a purchase order, then receive it against its line. Ordered stock is not available until it is received."),
    "Orders": ("Every purchase order and its lines.", "See which orders are open or partly received, and receive a line without retyping its IDs."),
    "Expiry": ("Expired lots and lots about to expire.", "Write off lots that have expired (an EXPIRATION movement) and watch the lots that expire within 60 days."),
    "Reports": ("Reports with filter and export.", "Low stock, expiring lots, valuation, history, order status and turnover. Filter the rows and export them to CSV."),
}

HINTS = {
    "Dashboard": "Start here. The orange card means attention is needed. Hover a card, a chart bar or an alert to see what it means. Nothing on this screen changes data.",
    "Inventory": "Each row is a medication. Quantities come from the stock ledger, not from a stored number. Hover a column title to learn what it means.",
    "Medications": "Type in the box to search by ID, name or manufacturer. Select a row to see its lots below, then use the buttons to continue with Dispense or Adjustment.",
    "Dispense": "1) Type a medication ID and press Show FEFO.  2) Set the quantity and the prescription number.  3) Press Confirm & dispense and answer the question.",
    "Adjustment": "Enter the batch ID (copy it from Medications or Dispense), the change (+ adds, - removes) and the employee. A change that would make the lot negative is refused.",
    "Purchasing & Receiving": "Two steps: create the order first, then receive it using the order ID and the line ID that the screen shows after creating it.",
    "Orders": "Select an order to see its lines. Orange or red status means goods are still to arrive. Press Receive this line to continue in Purchasing & Receiving with the IDs already filled in.",
    "Expiry": "The top table lists lots that expired and still hold stock. Select one and press Write off to remove its units from the balance. The lower table is a warning list: nothing to do yet.",
    "Reports": "Press a report, type in the filter box to narrow the rows, and press Export CSV to save what you see.",
}

KPI = {
    "Inventory value": "Value of all stock: quantity of each lot times its unit cost.",
    "Medications": "Number of medications in the catalog of this pharmacy.",
    "Below reorder point": "Medications whose usable stock is at or below their reorder point, even if an order is already on the way. Orange when above zero.",
    "Lots expiring in 60 days": "Lots with stock that expire within 60 days of the reference date of the data.",
    "Units on order": "Units still to arrive on open purchase orders (outstanding packages times package size).",
    "Open purchase orders": "Orders that are not fully received yet.",
    "Units dispensed, last 30 days": "Units dispensed in the 30 days that end at the reference date of the data.",
}

TIPS = {
    "inventory": {"table": "One row per medication. Orange rows are at or below the reorder point."},
    "dispense": {
        "medication": "ID of the medication to dispense, for example MED008. Find IDs in Medications.",
        "quantity": "Units of the medication's inventory unit (tablets, capsules, pens...), not packages.",
        "rx": "Prescription number. Required for every dispense.",
        "employee": "ID of the employee who dispenses, for example EMP003.",
        "table": "Lots that can be used, earliest expiration first. Expired and empty lots never appear.",
    },
    "adjust": {
        "batch": "ID of the lot to change, for example BAT00471. Copy it from Medications.",
        "delta": "Positive adds stock, negative removes it. It cannot take the lot below zero.",
        "employee": "ID of the employee who posts the adjustment.",
    },
    "procurement": {
        "supplier": "Supplier ID, for example SUP001.", "employee": "Employee who places the order.",
        "medication": "Medication ID to order.", "packages": "Number of packages (not units).",
        "unit_cost": "Cost of one inventory unit, for example 1.25.", "order_date": "Format YYYY-MM-DD.",
        "expected_date": "Date the supplier promises to deliver, YYYY-MM-DD, not before the order date.",
        "receive_po": "Order ID shown after creating the order.", "po_item": "Line ID shown after creating the order.",
        "receive_employee": "Employee who receives the goods.", "receive_packages": "Packages that arrived; cannot exceed the packages ordered.",
        "lot": "Lot number printed on the package. Must be new.", "receipt_date": "Format YYYY-MM-DD.",
        "expiry": "Expiration date of the lot, YYYY-MM-DD, after the receipt date.",
    },
    "expiry": {"employee": "Employee ID who writes the lot off, for example EMP002."},
    "reports": {"filter": "Type any text to show only the rows that contain it. The data are not changed."},
}

BUTTONS = {
    "Refresh": "Read the data again from the database.",
    "Show FEFO": "List the lots that would be used, earliest expiration first.",
    "Confirm & dispense": "Posts the dispense after you confirm in a dialog. The movement cannot be edited or deleted afterwards.",
    "Confirm adjustment": "Posts the adjustment after you confirm in a dialog. A mistake is corrected with another adjustment.",
    "Confirm & create PO": "Creates the purchase order after you confirm. It adds no stock yet.",
    "Confirm & receive": "Receives the packages after you confirm. It creates a new lot and adds its stock.",
    "Low stock / reorder": "Medications at or below their reorder point, with the units on order and a suggested order. It only recommends.",
    "Expiring ≤60 days": "Lots with stock that expire within 60 days.",
    "Inventory valuation": "Quantity and value of each medication.",
    "Transaction history": "The latest 200 stock movements: who, what, when.",
    "Order status": "Purchase orders and how much of each has been received.",
    "Turnover": "How fast each medication moves: usage, days of supply and annual turnover.",
    "Create order for the selected alert": "Opens Purchasing & Receiving with a proposed order (supplier, packages, cost and dates). Nothing is created until you confirm there.",
    "New order": "Go to Purchasing & Receiving to create a purchase order.",
    "Receive this line": "Go to Purchasing & Receiving with the order and the line already filled in.",
    "Write off selected lot": "Posts an EXPIRATION movement for all the units of the selected expired lot, after you confirm.",
    "Export CSV": "Save the rows of the report you see as a CSV file for Excel.",
    "Dispense this medication": "Go to Dispense with this medication already filled in.",
    "Adjust the selected lot": "Go to Adjustment with the selected lot already filled in.",
}

COLUMNS = {
    "On hand": "Units in stock: the sum of the signed movements of its lots, including expired units not yet written off.",
    "Usable": "Units in lots that have not expired and can be dispensed.",
    "Reorder point": "Stock level at or below which the medication should be reordered.",
    "Value": "On-hand quantity times unit cost.", "Earliest expiry": "Expiration date of the first lot that can still be dispensed.",
    "Status": "USABLE can be dispensed. EXPIRED is past its date. EMPTY has no stock.",
    "FEFO rank": "1 is the lot that will be used first.", "Available": "Units left in the lot.",
    "OnOrder": "Units on open orders that have not arrived.", "SuggestedPackages": "Packages to order to reach the target days on hand, counting the units on order.",
    "Package": "Inventory units in one package.", "Unit cost": "Cost of one inventory unit.",
    "DaysToExpiry": "Days between the reference date and the expiration date.",
    "Priority": "HIGH needs action first.", "Balance after": "Units in the lot after this movement: the running sum of the ledger.",
    "Change": "Positive adds stock, negative removes it.", "Outstanding": "Packages ordered that have not arrived yet.", "Type": "LOW_STOCK or EXPIRING_SOON.",
}


def _tip(widget, text: str) -> None:
    if widget is not None:
        widget.setToolTip(text)
        widget.setStatusTip(text)


def tooltip_headers(table: QTableWidget) -> None:
    for c in range(table.columnCount()):
        item = table.horizontalHeaderItem(c)
        if item is not None and item.text() in COLUMNS:
            item.setToolTip(COLUMNS[item.text()])


def tidy_table(table: QTableWidget) -> None:
    table.horizontalHeader().setToolTip("Click a column title to sort; click again to reverse.")
    fit_columns(table)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    tooltip_headers(table)


def add_hint(page, text: str) -> None:
    layout = page.layout()
    if isinstance(layout, QVBoxLayout):
        label = QLabel(text)
        label.setObjectName("hint")
        label.setWordWrap(True)
        layout.insertWidget(1, label)


def decorate(window) -> None:
    """Hints, tooltips and table tidying for every screen of the main window."""
    window.nav.setObjectName("nav")
    for i in range(window.nav.count()):
        item = window.nav.item(i)
        short, long = NAV[item.text().split("  ", 1)[-1]]
        item.setToolTip(long)
        item.setStatusTip(long)
    pages = {"Dashboard": window.dashboard, "Inventory": window.inventory, "Medications": window.catalog, "Dispense": window.dispense,
             "Adjustment": window.adjust, "Purchasing & Receiving": window.procurement, "Orders": window.orders, "Expiry": window.expiry,
             "Reports": window.reports}
    for name, page in pages.items():
        page.setObjectName("page")
        add_hint(page, HINTS[name])
        for label in page.findChildren(QLabel):
            if label.text() == name or label.text() in ("Inventory adjustment", "Purchasing & receiving"):
                label.setObjectName("title")
        for table in page.findChildren(QTableWidget):
            tidy_table(table)
        for button in page.findChildren(QPushButton):
            key = button.text().replace("&&", "&")  # a doubled ampersand shows as one in the button
            if key in BUTTONS:
                _tip(button, BUTTONS[key])
    for attr, text in TIPS["dispense"].items():
        _tip(getattr(window.dispense, attr, None), text)
    window.dispense.table.setToolTip(TIPS["dispense"]["table"])
    for attr, text in TIPS["adjust"].items():
        _tip(getattr(window.adjust, attr, None), text)
    for attr, text in TIPS["procurement"].items():
        _tip(getattr(window.procurement, attr, None), text)
    _tip(window.reports.filter, TIPS["reports"]["filter"])
    _tip(window.expiry.employee, TIPS["expiry"]["employee"])
    for table, text in ((window.orders.orders, "Newest open orders first. Select one to see its lines."), (window.orders.lines, "Lines of the selected order."),
                        (window.expiry.expired, "Expired lots with stock. Select one to write it off."), (window.expiry.soon, "Lots that expire within 60 days.")):
        _tip(table, text)
    _tip(window.catalog.ledger, "Every movement of the selected lot with the balance after it: this is why the lot holds the quantity it holds.")
    _tip(window.catalog.search, "Search by medication ID, name or manufacturer. The list narrows as you type.")
    for name, card in window.dashboard.cards.items():
        _tip(card, KPI[name])
        for child in card.findChildren(QLabel):
            _tip(child, KPI[name])
    _tip(window.dashboard.alerts, "Advice only. Nothing is ordered or posted automatically.")
    window.statusBar().showMessage("Hover any control for an explanation.")
