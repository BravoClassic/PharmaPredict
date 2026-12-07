"""Small shared pieces of the desktop screens: table cells that sort as numbers, date fields and table helpers."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from PySide6.QtGui import QFontMetrics
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QDateEdit, QTableWidget, QTableWidgetItem


class NumericItem(QTableWidgetItem):
    """A cell that shows a formatted number and sorts by its value (a plain cell would sort as text)."""

    def __lt__(self, other):  # noqa: D105
        a, b = self.data(Qt.ItemDataRole.UserRole), other.data(Qt.ItemDataRole.UserRole)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a < b
        return super().__lt__(other)


def cell(value: object, kind: str | None = None) -> QTableWidgetItem:
    """A read-only cell. Numbers get thousands separators, are right-aligned and sort by value.

    kind: "money" shows $1,234.56, "cost" shows $1.2345, anything else shows whole numbers as 1,234 and decimals with 2 places."""
    if isinstance(value, bool) or value is None or not isinstance(value, (int, float, Decimal)):
        item = QTableWidgetItem("" if value is None else str(value))
    else:
        number = float(value)
        if kind == "money":
            text = f"${number:,.2f}"
        elif kind == "cost":
            text = f"${number:,.4f}"
        elif isinstance(value, int):
            text = f"{value:,}"
        else:
            text = f"{number:,.2f}"
        item = NumericItem(text)
        item.setData(Qt.ItemDataRole.UserRole, number)
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


def begin_fill(table: QTableWidget) -> None:
    """Call before filling a table: sorting while rows are added would scramble them."""
    table.setSortingEnabled(False)


def fit_columns(table: QTableWidget) -> None:
    """Every column at least as wide as its (bold) title, and the last one takes the free space, so titles are never cut."""
    header = table.horizontalHeader()
    metrics = QFontMetrics(header.font())
    for c in range(table.columnCount()):
        item = table.horizontalHeaderItem(c)
        title = item.text() if item is not None else ""
        need = int(metrics.horizontalAdvance(title) * 1.15) + 34  # bold text, padding and the sort arrow
        table.setColumnWidth(c, max(table.columnWidth(c), need))
    header.setStretchLastSection(True)


def end_fill(table: QTableWidget) -> None:
    """Call after filling a table: clicking a column title sorts it. The order of the data is kept until then."""
    fit_columns(table)
    table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
    table.setSortingEnabled(True)


def date_edit(iso: str) -> QDateEdit:
    """A date field with a calendar pop-up. Its text() is YYYY-MM-DD, like the text fields it replaces."""
    edit = QDateEdit(QDate.fromString(iso, "yyyy-MM-dd"))
    edit.setDisplayFormat("yyyy-MM-dd")
    edit.setCalendarPopup(True)
    return edit


def to_date(value: date | datetime | str) -> QDate:
    if isinstance(value, datetime):
        value = value.date()
    return QDate.fromString(value.isoformat() if isinstance(value, date) else str(value)[:10], "yyyy-MM-dd")
