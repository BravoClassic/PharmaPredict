# User interface test evidence (TEST-04)

Primary user paths of the desktop application, checked against the seeded MySQL data (60 medications, 93,197 movements).

## Automated checks

The tests of the real figures read a **reference copy** of the workbook, `pharmapredict_reference` (built once by the
`reference_engine` fixture of `tests/db/conftest.py`, about 40 seconds, then kept), not the demonstration database. A rehearsal
with the application therefore never breaks them.

`tests/db/test_catalog_dashboard.py` starts the main window without showing it (Qt "offscreen" platform) and checks the
screens against the database. They are skipped when the full workbook is not loaded.

| Path | What is checked | Test |
|---|---|---|
| Menu | Seven entries in the expected order | `test_the_menu_has_the_seven_screens` |
| Dashboard | Medications 60, below reorder point 3, value $504,944, four alerts | `test_the_dashboard_shows_the_key_figures_and_alerts` |
| Medications | The list has 60 rows and shows the lots of the first one; searching `MED008` leaves one row; clearing restores 60 | `test_the_medication_search_narrows_the_list_and_shows_its_lots` |
| Reports | The filter hides non-matching rows and the data are unchanged | `test_the_report_filter_hides_rows_without_changing_the_data` |
| Help | Every screen has a hint; every button, field, menu entry and dashboard card has a tooltip | `test_every_screen_has_a_hint_and_every_control_a_tooltip` |
| Navigation | Medications sends a medication to Dispense (with its FEFO list) and a lot to Adjustment | `test_the_catalog_sends_a_medication_to_dispense_and_a_lot_to_adjustment` |
| Inventory | Medications at or below the reorder point are marked | `test_the_inventory_marks_the_medications_at_or_below_the_reorder_point` |
| New reports | Order status (200 latest orders, open first) and turnover (60 medications) | `test_the_new_reports_fill_the_table` and two service tests |
| Services behind the screens | Key figures, monthly series (14 months, 4,765,744 units), top medications, alerts that only recommend, catalog search, lots adding up to the stock | `test_catalog_dashboard.py` (six service tests and two for the new reports) |
| Dispense, adjustment, purchase order, receipt (services) | Posted movements, refusals, partial receipt | `test_backend_integration.py`, `test_mvp_services.py` |

## Screenshots

`python scripts/capture_ui_screenshots.py` runs the application without a window and saves one image per screen in
`docs/img/ui`: dashboard, inventory, medications and lots, dispense with the FEFO list, adjustment, purchasing and
receiving, and the four reports. It only reads.

## Manual cases (during the rehearsal)

Back up the database first (`docs/USER_GUIDE.md`, section 5). Mark each case after doing it on the screen.

| # | Case | Expected | Done |
|---|---|---|---|
| M-1 | Dispense 1 unit of MED008 with a prescription number, answer No in the dialog | Nothing is posted | |
| M-2 | Same, answer Yes | The dialog closes, Inventory shows 1 unit less, Reports > history shows a DISPENSE | |
| M-3 | Dispense 999999999 units | A refusal message; nothing is posted | |
| M-4 | Dispense without a prescription number | A message asks for it | |
| M-5 | Adjustment of +1 to a lot, then -1 | Two movements in the history | |
| M-6 | Adjustment that would make a lot negative | A refusal message | |
| M-7 | Create a one-line order, receive 1 package against its line with a new lot | New stock appears in Inventory | |
| M-8 | Receive more packages than ordered | A refusal message | |
| M-9 | Report > Export CSV | A CSV file is saved | |
| M-10 | Stop Docker, press Refresh on the Dashboard | "Database unavailable" and an error dialog, no crash | |
