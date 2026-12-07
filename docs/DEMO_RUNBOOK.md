# Phase III demo runbook and feature tour

Presenters: **Daniel Cardona** presents the database (parts 0 and 9) and **Dare Akinpelu** presents the application (parts 1 to 8). Total time: 45 minutes (plan in the Phase III report, Table D-1). One-page checklist for the day: `docs/PRESENTATION_DAY_CHECKLIST.md`. How to use each screen: `docs/USER_GUIDE.md`.

Keep the demo short and deterministic. Every step below uses the original data, so the numbers on screen match this page.

## Before class

1. Put the original data back and check it:
   `scripts/demo_db.sh restore`, then `scripts/demo_db.sh status` must show **93197** ledger rows and value **504943.6995**.
   (Make the backup first with `scripts/demo_db.sh backup` if `backups/pre-demo.sql` does not exist.)
2. Docker Desktop is open and `docker ps` shows `pharmapredict-mysql` up. If it is stopped: `docker start pharmapredict-mysql`.
   Do **not** run `docker compose up` on a machine whose container exists (it would create a second, empty server).
3. `source .venv/bin/activate`, then `python -m alembic current` shows `0009`.
4. `python scripts/demo_smoke.py` ends with **SMOKE TEST: PASS**. Do not start the live demo otherwise.
5. `python -m app` and leave the window on the Dashboard, behind the slides.

## Figures to expect on the original data

| Where | Figure |
|---|---|
| Dashboard cards | $504,944 inventory value, 60 medications, **3** below reorder point, **1** lot expiring in 60 days, 15,038 units on order, **2** open purchase orders, 360,444 units dispensed in 30 days |
| Status bar | `Connected to pharmapredict at 127.0.0.1:3307 | data as of 2016-11-07 20:55:35` |
| Alerts | Azithromycin 250 mg and Clonidine 0.1 mg (already ordered), Liraglutide 18 mg/3 mL (suggests 13 packages), Aripiprazole 10 mg (a lot expires in 13 days, EXPIRING_SOON) |
| Open orders | PO00252 (partial, 46 packages outstanding) and PO00262 (open, 191 outstanding) |
| Expiry screen | No expired stock; one lot (BAT00101, Aripiprazole 10 mg, 2,190 units) expires in 13 days |

The dates of the data end on 2016-11-07: the application treats that moment as "now".

## Live demo sequence

### 0. Rules inside the database (Daniel Cardona, 8 minutes)
Run `python scripts/sql_evidence.py` or open `docs/SQL_EVIDENCE.md` and show, on the real data: a dispense of one unit more than the lot holds is refused (R4), a ledger edit and a delete are refused (R4c), a received line of another order is refused (R3), and a CHECK violation is refused (R9). Nothing is changed: every attempt is rolled back.

### 1. Tour of the window (1 minute)
- Left menu with **nine screens**; press **Ctrl+1 to Ctrl+9** (Cmd on a Mac) to jump between them.
- **Help** menu: user guide, keyboard shortcuts, About.
- Status bar: the database in use and the reference date of the data.
- Hover a card, a menu entry, a button or a column title: every control has a tooltip, and each screen starts with an orange hint.

### 2. Dashboard (2 minutes)
- Seven cards; the orange ones (below reorder point, expiring lots) need attention.
- Three charts: top 8 by value (horizontal bars), units per month (line), top 8 by usage in 30 days. Hover a bar or a point for the exact figure.
- Alerts table: advisory only, nothing is ordered or posted by itself.
- **Refresh** several times: the charts stay in place.

### 3. Inventory and Medications (2 minutes)
- Inventory: one row per medication; orange rows are at or below their reorder point. **Click a column title to sort** (numbers sort as numbers, thousands are separated). The quantity is read from MySQL and is the sum of the signed movements of the lots.
- Medications: type `gaba` in the search box; the table narrows as you type. Select **MED008, Gabapentin 300 mg**: its lots appear below with status USABLE, EXPIRED or EMPTY.
- Select a lot and open the tab **Ledger of the selected lot**: every movement with the **balance after it**. The last balance is the stock of the lot; this is the ledger idea of the project made visible.

### 4. FEFO and dispense (3 minutes)
- Press *Dispense this medication* (from Medications) and Dispense opens with MED008 filled in. Press **Show FEFO**: only lots with stock that have not expired, earliest expiration first (rank 1).
- Type quantity 1, a demo prescription number (for example RX-DEMO-0001). Start typing an employee in the box: the field **auto-completes** (`EMP003`).
- Press **Confirm & dispense**, show the confirmation dialog, answer Yes.
- Go to Inventory and Reports > Transaction history: the quantity went down by one and the new DISPENSE movement is at the top. *(This changes the stock: restore afterwards.)*

### 5. Adjustment (2 minutes)
- In Medications select a lot and press *Adjust the selected lot*; Adjustment opens with the batch filled in (the batch field also auto-completes by ID, lot or medication).
- Post +1 and confirm. Then try a change that would make the lot negative: the system refuses and nothing is posted.

### 6. Order from an alert, purchase order and receipt (4 minutes)
- Dashboard: select the alert **Liraglutide 18 mg/3 mL (LOW_STOCK)** and press **Create order for the selected alert**.
- Purchasing & Receiving opens with supplier, **13 packages**, unit cost and dates **proposed**. Say it clearly: the system only proposes; nothing exists until a person presses **Confirm & create PO** (business rule seven). Dates are picked with a calendar.
- Confirm. The screen returns the order ID and the line ID.
- Open **Orders**: the new order is at the top with its line. Select the line and press **Receive this line**: the receipt form opens with the order and line filled in.
- Enter a new lot number and a future expiration date, one package, and confirm. Open Inventory: the stock grew; ordered stock does not count until it is received. *(Restore afterwards.)*

### 7. Expiry (1 minute)
- Open **Expiry**. The top table is empty on this data (message "No expired stock"); the lower table shows the lot that expires in 13 days.
- Explain the write-off: when a lot has expired, select it and press **Write off selected lot**; after a confirmation the system posts an EXPIRATION movement for the whole balance, so the stock is corrected through the ledger and never by editing a number. (There is no expired lot in the original data; this action is proved by an automated test on a scratch database.)

### 8. Reports (2 minutes)
- Low stock / reorder, Expiring <= 60 days, Inventory valuation, Transaction history, Order status and Turnover.
- Type in the filter box to narrow rows; sort a column; press **Export CSV** once.

### 9. Tests, performance and recovery (both presenters, 4 minutes)
- Run `python -m pytest -q` (or show the last green run): **405 tests**.
- Show `docs/PERFORMANCE.md` (balances about 2.7 times faster, FEFO dispense about 11 times faster).
- Show `docs/DB_INSTALL_BACKUP_RECOVERY.md`, section 7: a backup restored with identical counts and balances.
- After the demo: `scripts/demo_db.sh restore`.

## Features to show off (checklist)

- [ ] Nine screens, Ctrl+1 to Ctrl+9, Help menu, status bar with database and data date
- [ ] Hints on every screen and tooltips on every control
- [ ] Dashboard: cards, three charts with hover, advisory alerts, stable Refresh
- [ ] Sortable tables with formatted numbers
- [ ] Search and lots with status colors; ledger of a lot with running balance
- [ ] Auto-complete of medication, supplier, employee and batch IDs; calendar for dates
- [ ] FEFO list that excludes expired and empty lots
- [ ] Dispense and adjustment with confirmation; a negative balance is refused
- [ ] Order proposed from an alert, confirmed by a person
- [ ] Orders list and receipt prefilled from a line
- [ ] Expiry screen and write-off through the ledger
- [ ] Reports, filter and CSV export
- [ ] The database refuses invalid changes even outside the application (part 0)

## Talking points

- The database is the source of truth; the application is a client of its rules.
- Stock balance is derived from the signed ledger, and the ledger cannot be edited or deleted.
- FEFO is enforced by the database and service layer.
- Purchase orders and receipts are separate, so partial deliveries are supported.
- High-impact actions (dispense, adjustment, order, receipt, write-off) need explicit confirmation.
- The advisory layer recommends and pre-fills; it never purchases or changes stock by itself.
- The synthetic data set is for academic demonstration and contains no patient production data.

## Fallback if the screens fail

Do not troubleshoot live for more than a minute.

```
python -m app stock --pharmacy LOC001
python -m app fefo MED008 --pharmacy LOC001
```

Then show the views directly in MySQL:

```
SELECT * FROM vw_inventory_summary LIMIT 10;
SELECT * FROM vw_reorder_suggestion WHERE BelowReorderPoint = 1;  -- low stock; vw_low_stock is empty with this data because each low medication already has an order in flight
SELECT * FROM vw_expiring_60d;
SELECT * FROM vw_fefo_queue LIMIT 20;
```

The database is the primary course deliverable even if the desktop interface cannot be launched.

## Evidence to capture before submission

`python scripts/capture_ui_screenshots.py` photographs the screens without a window (files in `docs/img/ui`, 13 images: dashboard, inventory, medications, dispense, adjustment, purchasing, orders, expiry, lot ledger and four reports).

- Dispense confirmation and transaction history after a dispense
- Adjustment confirmation or result
- Purchase order creation result and receipt result
- MySQL schema and key tables in Workbench
- `python scripts/demo_smoke.py` showing PASS
- GitHub test workflow showing green
