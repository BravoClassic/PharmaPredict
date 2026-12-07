"""Read-only catalog and dashboard services, and the desktop screens built on them (TEST-04).

They read a reference copy of the workbook (conftest, reference_engine), so a demonstration on the real database does
not affect them. They are skipped when the workbook is not available.
"""
import os

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.catalog import CatalogService, DashboardService, ReportExtras

PHARMACY = "LOC001"


@pytest.fixture
def session(reference_engine):
    with Session(reference_engine) as s:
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
def window(reference_engine):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from app.db import make_session_factory
    from app.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    win = MainWindow(make_session_factory(reference_engine))
    app.processEvents()
    return win


def test_the_menu_has_the_seven_screens(window):
    assert [window.nav.item(i).text().split("  ", 1)[-1] for i in range(window.nav.count())] == [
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


# ---------------------------------------------------------------- extra reports, help and navigation between screens
def test_the_order_status_report_lists_open_orders_first(session):
    rows = ReportExtras(session).purchase_orders(PHARMACY)
    assert len(rows) == 200  # the report shows the latest 200 orders, open ones first
    assert {r["POStatus"] for r in rows[:2]} == {"OPEN", "PARTIAL"}
    assert sum(1 for r in rows if r["POStatus"] != "RECEIVED") == 2
    assert len(ReportExtras(session).purchase_orders(PHARMACY, limit=1000)) == 262


def test_the_turnover_report_has_a_row_per_medication_and_sorts_by_turnover(session):
    rows = ReportExtras(session).turnover(PHARMACY)
    assert len(rows) == 60
    values = [float(r["AnnualizedTurnover"]) for r in rows if r["AnnualizedTurnover"] is not None]
    assert values == sorted(values, reverse=True)


def test_every_screen_has_a_hint_and_every_control_a_tooltip(window):
    from PySide6.QtWidgets import QLabel, QPushButton

    for page in (window.dashboard, window.inventory, window.catalog, window.dispense, window.adjust, window.procurement, window.reports):
        assert any(l.objectName() == "hint" and len(l.text()) > 40 for l in page.findChildren(QLabel)), page
        for button in page.findChildren(QPushButton):
            assert button.toolTip(), f"no tooltip on {button.text()!r}"
    assert all(window.nav.item(i).toolTip() for i in range(window.nav.count()))
    assert all(card.toolTip() for card in window.dashboard.cards.values())
    for field in (window.dispense.medication, window.dispense.rx, window.adjust.batch, window.procurement.supplier, window.reports.filter):
        assert field.toolTip()


def test_the_catalog_sends_a_medication_to_dispense_and_a_lot_to_adjustment(window):
    cat = window.catalog
    cat.search.setText("MED008")
    cat.to_dispense.click()
    assert window.dispense.medication.text() == "MED008" and window.nav.currentRow() == 3 and window.dispense.table.rowCount() > 0
    window.nav.setCurrentRow(2)
    cat.lots.selectRow(0)
    batch = cat.lots.item(0, 0).text()
    cat.to_adjust.click()
    assert window.adjust.batch.text() == batch and window.nav.currentRow() == 4


def test_the_inventory_marks_the_medications_at_or_below_the_reorder_point(window):
    inv = window.inventory.table
    marked = {inv.item(r, 0).text() for r in range(inv.rowCount()) if inv.item(r, 0).toolTip()}
    assert {"MED012", "MED033", "MED040"} <= marked


def test_the_new_reports_fill_the_table(window):
    window.reports.orders()
    assert window.reports.table.rowCount() == 200
    window.reports.turnover()
    assert window.reports.table.rowCount() == 60


def test_refreshing_the_dashboard_keeps_the_same_two_charts_filled_with_the_data(window):
    dash = window.dashboard
    charts = (dash.top_chart, dash.month_chart)
    for _ in range(3):
        dash.refresh()
    assert (dash.top_chart, dash.month_chart) == charts and dash.charts.count() == 2  # no widget is replaced
    assert [len(c.chart().series()) for c in charts] == [1, 1]
    assert [c.chart().series()[0].barSets()[0].count() for c in charts] == [8, 14]
