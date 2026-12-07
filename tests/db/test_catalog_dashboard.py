"""Read-only catalog and dashboard services, and the desktop screens built on them (TEST-04).

They read the loaded workbook, so they are skipped when the database does not hold it.
"""
import os

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.catalog import CatalogService, DashboardService

PHARMACY = "LOC001"


@pytest.fixture
def session(engine):
    with engine.connect() as conn:
        lots = conn.scalar(text("SELECT COUNT(*) FROM InventoryBatch"))
        conn.rollback()
    if lots != 504:
        pytest.skip("the full workbook is not loaded in this database")
    with Session(engine) as s:
        yield s
        s.rollback()


def test_the_key_figures_agree_with_the_reconciled_data(session):
    f = DashboardService(session).key_figures(PHARMACY)
    assert float(f["inventory_value"]) == pytest.approx(504943.6995)
    assert (f["medications"], f["below_reorder_point"], f["expiring_lots"], f["open_orders"]) == (60, 3, 1, 2)
    assert int(f["units_on_order"]) == 15038


def test_the_monthly_series_adds_up_to_every_dispensed_unit(session):
    months = DashboardService(session).dispensed_by_month(PHARMACY)
    assert len(months) == 14 and months[0][0] == "2015-10" and months[-1][0] == "2016-11"
    assert sum(u for _, u in months) == 4_765_744  # the DISPENSE total of the workbook ledger


def test_the_top_medications_are_ordered_by_value(session):
    top = DashboardService(session).top_by_value(PHARMACY, 8)
    values = [v for _, v in top]
    assert len(top) == 8 and values == sorted(values, reverse=True)


def test_the_alerts_only_recommend(session):
    before = session.scalar(text("SELECT COUNT(*) FROM InventoryTransaction"))
    alerts = DashboardService(session).alerts(PHARMACY)
    assert {a.kind for a in alerts} <= {"LOW_STOCK", "EXPIRING_SOON"} and len(alerts) == 4
    assert session.scalar(text("SELECT COUNT(*) FROM InventoryTransaction")) == before


def test_the_catalog_searches_by_id_name_and_manufacturer(session):
    svc = CatalogService(session)
    assert len(svc.medications(PHARMACY)) == 60
    assert [r["MedicationID"] for r in svc.medications(PHARMACY, "MED008")] == ["MED008"]
    assert all("amox" in r["DisplayName"].lower() for r in svc.medications(PHARMACY, "amox")) and svc.medications(PHARMACY, "amox")
    assert svc.medications(PHARMACY, "no such drug") == []
    maker = svc.medications(PHARMACY)[0]["Manufacturer"]
    assert all(r["Manufacturer"] == maker for r in svc.medications(PHARMACY, maker))


def test_the_lots_of_a_medication_add_up_to_its_stock_and_carry_a_status(session):
    svc = CatalogService(session)
    for med in svc.medications(PHARMACY)[:10]:
        lots = svc.lots(PHARMACY, med["MedicationID"])
        assert sum(int(l["QuantityOnHand"]) for l in lots) == int(med["QuantityOnHand"])
        assert sum(int(l["QuantityOnHand"]) for l in lots if l["Status"] == "USABLE") == int(med["UsableQuantity"])
        assert all((l["Status"] == "EMPTY") == (l["QuantityOnHand"] <= 0) for l in lots)


# ---------------------------------------------------------------- the screens (no window is shown)
@pytest.fixture
def window(engine, session):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from app.db import make_session_factory
    from app.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    win = MainWindow(make_session_factory(engine))
    app.processEvents()
    return win


def test_the_menu_has_the_seven_screens(window):
    assert [window.nav.item(i).text() for i in range(window.nav.count())] == [
        "Dashboard", "Inventory", "Medications", "Dispense", "Adjustment", "Purchasing & Receiving", "Reports"]
    assert window.stack.count() == 7


def test_the_dashboard_shows_the_key_figures_and_alerts(window):
    cards = {k: c.value.text() for k, c in window.dashboard.cards.items()}
    assert cards["Medications"] == "60" and cards["Below reorder point"] == "3" and cards["Inventory value"] == "$504,944"
    assert window.dashboard.alerts.rowCount() == 4


def test_the_medication_search_narrows_the_list_and_shows_its_lots(window):
    cat = window.catalog
    assert cat.medications.rowCount() == 60 and cat.lots.rowCount() > 0
    cat.search.setText("MED008")
    assert cat.medications.rowCount() == 1 and cat.lots.rowCount() > 0
    cat.search.setText("")
    assert cat.medications.rowCount() == 60


def test_the_report_filter_hides_rows_without_changing_the_data(window):
    rep = window.reports
    rep.valuation()
    total = rep.table.rowCount()
    rep.filter.setText("zzzz-no-match")
    assert all(rep.table.isRowHidden(r) for r in range(total))
    rep.filter.setText("")
    assert not any(rep.table.isRowHidden(r) for r in range(total)) and len(rep.current_rows) == total
