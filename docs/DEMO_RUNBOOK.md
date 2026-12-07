# Phase III demo runbook

Presenters: **Daniel Cardona** presents the database (sections 0 and 7 below) and **Dare Akinpelu** presents the application (sections 1 to 6). Total time: 45 minutes (plan in the Phase III report, Table D-1).

Use this sequence for the December 8 demonstration. Keep the demo short and deterministic.

## Before class

0. Put the original data back: `scripts/demo_db.sh restore` (it must show 93197 ledger rows and value 504943.6995). The dashboard then shows $504,944, the same figure as the reports. Make the backup first with `scripts/demo_db.sh backup` if `backups/pre-demo.sql` does not exist.

1. Start MySQL:
   docker compose up -d --wait
2. Activate the virtual environment:
   source .venv/bin/activate
3. Confirm the schema is current:
   alembic current
4. If the database is empty, import the approved synthetic workbook:
   python scripts/import_workbook.py --workbook data/Hinkle_Pharmacy_Synthetic_Dataset.xlsx
5. Run the non-destructive smoke test:
   python scripts/demo_smoke.py
   Do not start the live demo unless the last line is: SMOKE TEST: PASS
6. Launch the desktop app:
   python -m app

## Live demo sequence

### 0. Rules inside the database (Daniel Cardona, 8 minutes)
Run `python scripts/sql_evidence.py` or open `docs/SQL_EVIDENCE.md` and show, on the real data: a dispense of one unit more than the lot holds is refused (R4), a ledger edit and a delete are refused (R4c), a received line of another order is refused (R3), and a CHECK violation is refused (R9). Nothing is changed: every attempt is rolled back.

### 1. Dashboard, inventory and medications
- Open Dashboard: key figures, the two charts and the alerts (advisory only).
- Open Medications: type a name in the search box and show the lots of the selected medication with their status. Press *Dispense this medication* to jump to Dispense with the medication filled in.
- Point the cursor at a card, a menu entry or a button: every control has a tooltip.
- Open Inventory.
- Point out that quantities and values are read from MySQL, not a spreadsheet.
- Explain that quantity on hand is derived from signed inventory movements.

### 2. FEFO
- Open Dispense.
- Enter a medication ID with stock.
- Click Show FEFO.
- Explain that only positive, unexpired lots appear and the earliest-expiring lot is ranked first.

### 3. Dispense
- Enter quantity 1, a demo Rx number, and employee ID EMP003.
- Click Confirm & dispense.
- Show the confirmation dialog before committing.
- Return to Inventory and show the quantity decreased.
- Open Reports > Transaction history and show the new DISPENSE movement.

### 4. Adjustment
- Copy a batch ID from the FEFO screen.
- Open Adjustment.
- Post a small +1 or -1 adjustment.
- Show the explicit confirmation dialog.
- Refresh Inventory / history to show the ledger change.

### 5. Purchasing and receiving
- Open Purchasing & Receiving.
- Create a one-line PO for a medication.
- The screen returns the Purchase Order ID and PO Item ID.
- Receive one package against that exact line using a new lot number and future expiration date.
- Refresh Inventory and show the new stock.
- Explain that ordered stock is not available inventory until it is received.

### 6. Reports
Show only the four required outputs:
- Low stock / reorder
- Expiring <=60 days
- Inventory valuation
- Transaction history
- Use Export CSV once to demonstrate report output.

### 7. Tests, performance and recovery (both presenters, 4 minutes)
- Run `python -m pytest -q` (or show the last green run): 377 tests.
- Show `docs/PERFORMANCE.md` (balances about 2.7 times faster, FEFO dispense about 11 times faster).
- Show `docs/DB_INSTALL_BACKUP_RECOVERY.md` section 7: a backup restored with identical counts and balances.

## Talking points

- The database is the source of truth.
- Stock balance is derived from the signed ledger.
- FEFO is enforced by the database/service layer.
- Purchase orders and receipts are separate so partial deliveries are supported.
- High-impact actions require explicit user confirmation.
- The advisory/reorder layer recommends; it does not autonomously purchase or mutate stock.
- The synthetic dataset is for academic demonstration and contains no patient production data.

## Fallback if the GUI fails

Do not troubleshoot live for several minutes.

Run:
python -m app.cli stock --pharmacy LOC001
python -m app.cli fefo MED001 --pharmacy LOC001

Then show MySQL views directly:
SELECT * FROM vw_inventory_summary LIMIT 10;
SELECT * FROM vw_reorder_suggestion WHERE BelowReorderPoint = 1;  -- low stock; vw_low_stock is empty with this data because each low medication already has an order in flight
SELECT * FROM vw_expiring_60d;
SELECT * FROM vw_fefo_queue LIMIT 20;

The database implementation remains the primary course deliverable even if the desktop UI cannot be launched.

## Evidence to capture before submission

The screens can be photographed without a window by `python scripts/capture_ui_screenshots.py` (files in `docs/img/ui`).

- Inventory screen
- FEFO screen
- Dispense confirmation
- Transaction history after dispense
- Adjustment confirmation/result
- PO creation result
- Receipt result
- Low-stock report
- Expiry report
- Valuation report
- MySQL schema / key tables in Workbench
- python scripts/demo_smoke.py showing PASS
- GitHub test workflow showing green
