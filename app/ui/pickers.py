"""Auto-complete for the ID fields: type a few letters of a name or an ID and pick from the list."""
from __future__ import annotations

from PySide6.QtCore import QStringListModel, Qt
from PySide6.QtWidgets import QCompleter

from app.catalog import LookupService
from app.db import session_scope

SEPARATOR = " · "
PHARMACY_ID = "LOC001"


class IdCompleter(QCompleter):
    """Shows 'ID · name' in the list but puts only the ID in the field."""

    def __init__(self, pairs: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self._model = QStringListModel([f"{i}{SEPARATOR}{n}" for i, n in pairs], self)  # owned by the completer
        self.setModel(self._model)
        self.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setFilterMode(Qt.MatchFlag.MatchContains)
        self.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.setMaxVisibleItems(12)

    def pathFromIndex(self, index):  # noqa: N802
        return str(index.data()).split(SEPARATOR, 1)[0]

    def splitPath(self, path):  # noqa: N802
        return [path]


def attach(field, pairs: list[tuple[str, str]]) -> None:
    completer = IdCompleter(pairs, field)
    field.setCompleter(completer)
    field._id_completer = completer  # keep a reference


def attach_all(window, factory) -> None:
    """Load the lists once and attach them to every ID field of the screens (call again after data changes)."""
    with session_scope(factory) as session:
        lookups = LookupService(session)
        medications, suppliers, employees = lookups.medications(), lookups.suppliers(), lookups.employees()
        batches = lookups.batches(PHARMACY_ID)
    for field in (window.dispense.medication, window.procurement.medication):
        attach(field, medications)
    attach(window.procurement.supplier, suppliers)
    for field in (window.dispense.employee, window.adjust.employee, window.procurement.employee, window.procurement.receive_employee, window.expiry.employee):
        attach(field, employees)
    attach(window.adjust.batch, batches)
