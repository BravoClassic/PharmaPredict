"""Read-only catalog and dashboard services, and the desktop screens built on them (TEST-04).

They read a reference copy of the workbook (conftest, reference_engine), so a demonstration on the real database does
not affect them. They are skipped when the workbook is not available.
"""
import os

from PySide6.QtCore import Qt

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


def test_the_menu_has_the_nine_screens(window):
    assert [window.nav.item(i).text().split("  ", 1)[-1] for i in range(window.nav.count())] == [
        "Dashboard", "Inventory", "Medications", "Dispense", "Adjustment", "Purchasing & Receiving", "Orders", "Expiry", "Reports"]
    assert window.stack.count() == 9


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


def test_refreshing_the_dashboard_keeps_the_same_three_charts_filled_with_the_data(window):
    dash = window.dashboard
    charts = (dash.top_chart, dash.month_chart, dash.usage_chart)
    for _ in range(3):
        dash.refresh()
    assert (dash.top_chart, dash.month_chart, dash.usage_chart) == charts and dash.charts.count() == 3  # no widget is replaced
    assert [len(c.chart().series()) for c in charts] == [1, 1, 1]
    assert [c.chart().series()[0].barSets()[0].count() for c in (charts[0], charts[2])] == [8, 8]
    assert charts[1].chart().series()[0].count() == 14  # a point for each month


# ---------------------------------------------------------------- improvements: lookups, drafts, ledger, sorting, write-off
def test_the_lot_ledger_ends_with_the_balance_of_the_lot(session):
    svc = CatalogService(session)
    med = svc.medications(PHARMACY)[0]["MedicationID"]
    for lot in svc.lots(PHARMACY, med)[:5]:
        ledger = svc.lot_ledger(lot["BatchID"])
        assert ledger and int(ledger[-1]["BalanceAfter"]) == int(lot["QuantityOnHand"])


def test_the_lookups_list_ids_with_names(session):
    from app.catalog import LookupService

    look = LookupService(session)
    assert len(look.medications()) == 60
    assert any(i == "MED008" for i, _ in look.medications())
    assert look.suppliers() and look.employees() and look.batches(PHARMACY)


def test_the_order_draft_proposes_a_supplier_packages_and_dates(session):
    from app.catalog import OrderDraftService

    draft = OrderDraftService(session).draft(PHARMACY, "MED033")
    assert draft["supplier_id"] and draft["packages"] >= 1 and draft["expected_date"] >= draft["order_date"]


def test_the_usage_series_is_ordered(session):
    top = DashboardService(session).top_usage_30d(PHARMACY, 8)
    assert len(top) == 8 and [v for _, v in top] == sorted((v for _, v in top), reverse=True)


def test_numbers_sort_by_value_and_dates_pick_with_a_calendar(window):
    from app.ui.widgets import cell, date_edit

    assert cell(1234).text() == "1,234" and cell(1234).textAlignment() & Qt.AlignmentFlag.AlignRight
    assert cell(1234.5, "money").text() == "$1,234.50"
    assert cell(9) < cell(10)  # numeric, not alphabetical
    assert date_edit("2016-11-07").text() == "2016-11-07"
    assert window.procurement.order_date.text() == window.procurement.order_date.text().strip()


def test_sorting_a_column_keeps_the_selected_medication_correct(window):
    cat = window.catalog
    cat.medications.sortItems(5, Qt.SortOrder.DescendingOrder)  # by units on hand
    cat.medications.selectRow(0)
    chosen = cat.selected_medication()
    assert chosen["MedicationID"] == cat.medications.item(0, 0).text()
    assert cat.lots.rowCount() > 0


def test_the_shortcuts_the_help_menu_and_the_status_bar(window):
    assert window.menuBar().actions()[0].text() == "Help"
    assert "pharmapredict_reference" in window.connection.text() and "2016-11-07" in window.connection.text()
    assert window.adjust.batch.completer() is not None and window.dispense.medication.completer() is not None


def test_the_orders_screen_lists_orders_and_prefills_a_receipt(window):
    page = window.orders
    assert page.orders.rowCount() > 0
    page.orders.selectRow(0)
    page.load_lines()
    assert page.lines.rowCount() > 0
    got = []
    page.receive_requested.connect(lambda *a: got.append(a))
    window.nav.setCurrentRow(6)
    page.lines.selectRow(0)
    page.update_buttons()
    if page.receive.isEnabled():
        page.request_receive()
        assert got and window.nav.currentRow() == 5 and window.procurement.receive_po.text() == got[0][0]


def test_creating_an_order_from_an_alert_only_prefills_the_form(window):
    d = window.dashboard
    before = window.orders.orders.rowCount()
    for r in range(d.alerts.rowCount()):
        if d.alerts.item(r, 1).text() == "LOW_STOCK":
            d.alerts.setCurrentCell(r, 1)
            break
    assert d.order_button.isEnabled()
    d.order_button.click()
    assert window.nav.currentRow() == 5 and window.procurement.medication.text().startswith("MED")
    assert int(window.procurement.packages.value()) >= 1
    assert window.orders.orders.rowCount() == before  # nothing was created


def test_the_expiry_screen_with_nothing_expired_says_so(window):
    assert window.expiry.expired.rowCount() == 0 and "nothing to write off" in window.expiry.empty.text()
    assert not window.expiry.write_off.isEnabled()


# ---------------------------------------------------------------- write-off of expired lots (scratch database)
def test_an_expired_lot_is_written_off_through_the_ledger(stock):
    from app.db import make_session_factory, session_scope
    from app.lifecycle import LifecycleService

    factory = make_session_factory(stock)
    with session_scope(factory) as s:
        svc = LifecycleService(s)
        assert svc.expired_lots(PHARMACY) == []
        with pytest.raises(ValueError):
            svc.write_off(batch_id="BAT00001", employee_id="EMP002")  # not expired yet
    with stock.begin() as conn:
        conn.execute(text("UPDATE InventoryBatch SET ExpirationDate = '2015-11-01' WHERE BatchID = 'BAT00001'"))
    with session_scope(factory) as s:
        svc = LifecycleService(s)
        assert [r["BatchID"] for r in svc.expired_lots(PHARMACY)] == ["BAT00001"]
        result = svc.write_off(batch_id="BAT00001", employee_id="EMP002")
    with Session(stock) as s:
        assert s.scalar(text("SELECT QuantityOnHand FROM vw_batch_balance WHERE BatchID='BAT00001'")) == 0
        row = s.execute(text("SELECT TransactionType, QuantityChange FROM InventoryTransaction WHERE BatchID='BAT00001' AND TransactionType='EXPIRATION'")).one()
        assert (row[0], int(row[1])) == ("EXPIRATION", -70)
    assert result is not None
    with session_scope(factory) as s:
        with pytest.raises(ValueError):
            LifecycleService(s).write_off(batch_id="BAT00001", employee_id="EMP002")  # nothing left
