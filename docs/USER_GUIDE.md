# PharmaPredict user guide (DEP-03)

How to start the desktop application and use its nine screens. For a first installation of the database see
`docs/LOCAL_SETUP.md`; for backups see `docs/DB_INSTALL_BACKUP_RECOVERY.md`.

## 1. Before you start

- Docker Desktop is running and the MySQL container `pharmapredict-mysql` is up (`docker ps`). If it is stopped:
  `docker start pharmapredict-mysql`.
- The file `.env` holds the connection settings (never commit it).
- The virtual environment is installed: `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`.

**Do not run `docker compose up` on a machine whose container already exists.** It would create a second, empty server.
Use it only on a new machine, with `MYSQL_ROOT_PASSWORD` in `.env`.

## 2. Start on a Mac

```bash
cd ~/Documents/PharmaPredict
source .venv/bin/activate
python -m alembic current           # must print 0009 (head)
python scripts/demo_smoke.py        # must end with SMOKE TEST: PASS
python -m app                       # opens the window
```

If the window does not appear, look for the Python icon in the Dock. The same inventory functions exist on the command line:
`python -m app stock --pharmacy LOC001`, `python -m app fefo MED008 --pharmacy LOC001`.

## 3. The screens

| Screen | What it is for | Writes data? |
|---|---|---|
| Dashboard | Key figures, three charts and the advisory alerts. *Create order for the selected alert* opens a proposed order. | No |
| Inventory | Stock, reorder point, value and earliest expiration of each medication. | No |
| Medications | Search the catalog; the lots of the selected medication, with status. | No |
| Dispense | FEFO list of lots and dispensing by prescription. | **Yes**, after a confirmation |
| Adjustment | A signed change to one lot. | **Yes**, after a confirmation |
| Purchasing & Receiving | Create a purchase order and receive it against its line. | **Yes**, after a confirmation |
| Orders | Every purchase order with its lines; *Receive this line* opens Purchasing & Receiving filled in. | No |
| Expiry | Expired lots and lots that expire in 60 days; *Write off selected lot* posts an EXPIRATION movement. | **Yes**, after a confirmation |
| Reports | Low stock, expiring lots, valuation, transaction history, order status, turnover, filter and CSV export. | No |

## 4. Help inside the application

- **Hover** any menu entry, button, field, dashboard card, chart bar or column title to read what it means. The same text
  appears in the status bar at the bottom.
- Each screen starts with an **orange hint** that says what to do first.
- **Orange rows** in Inventory (and orange cards in the Dashboard) mean attention is needed: at or below the reorder point.
- In **Medications**, select a medication and press *Dispense this medication*, or select a lot and press *Adjust the
  selected lot*. The next screen opens with the data already filled in.
- **Click a column title** to sort a table; click again to reverse. Numbers have thousands separators and are right-aligned.
- **Dates** are chosen with a calendar. **IDs auto-complete**: type part of a name or an ID and pick from the list.
- **Ctrl+1 to Ctrl+9** (Cmd on a Mac) open the nine screens. The **Help** menu has this guide, the shortcuts and an About box. The status bar shows the database and the reference date of the data.
- In **Medications**, the tab *Ledger of the selected lot* shows every movement with the balance after it.
- **Reports** now also include *Order status* and *Turnover*.

## 5. Common tasks

**Dispense.** Open Dispense, type a medication ID (for example MED008), press *Show FEFO*, set the quantity, type a
prescription number and press *Confirm & dispense*. Check the dialog and answer *Yes*. The FEFO list shows only lots with
stock that have not expired, earliest expiration first. A request larger than the stock is refused and nothing is posted.

**Adjust a lot.** Copy a batch ID from the FEFO list or from Medications. Open Adjustment, enter the batch, a positive or
negative quantity and the employee, and confirm. A change that would make the balance negative is refused.

**Order and receive.** In Purchasing & Receiving create a one-line order (medication, packages, unit cost). The screen
returns the order ID and the line ID. Receive against that exact line with a new lot number and a future expiration date.
Ordered stock is not available until it is received. A receipt cannot exceed the packages ordered.

**Order from an alert.** In the Dashboard select a LOW_STOCK alert and press *Create order for the selected alert*. Purchasing & Receiving opens with supplier, packages, cost and dates proposed. Nothing is created until you press *Confirm & create PO*.

**Receive from the list.** In Orders select an order and a line and press *Receive this line*; enter the lot number and the expiration date and confirm.

**Write off expired stock.** In Expiry select an expired lot and press *Write off selected lot*. After the confirmation the whole balance of the lot leaves the stock as an EXPIRATION movement.

**Reports.** Press a report button, type in *Filter rows* to narrow it, and press *Export CSV* to save what is shown.

## 6. Rehearse without ruining the data

Every dispense, adjustment, order and receipt is permanent: the ledger cannot be edited or deleted, and a mistake is corrected
with an adjustment. After a rehearsal the database no longer holds the original figures (the dashboard value changes, the
ledger grows). Use the helper script to save the original data once and put it back as many times as needed:

```bash
scripts/demo_db.sh backup     # once, while the data are original: saves backups/pre-demo.sql
scripts/demo_db.sh restore    # after every rehearsal, and before the real demonstration
scripts/demo_db.sh status     # ledger rows (93197) and inventory value (504943.6995) of the original data
scripts/demo_db.sh reset      # no backup? rebuilds from the migrations and the workbook (about 40 seconds)
```

The automated tests do **not** depend on the state of this database: they read their own reference copy
(`pharmapredict_reference`), so a rehearsal never breaks them. The manual commands behind the script are:

```bash
mkdir -p backups
docker exec pharmapredict-mysql sh -c 'mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers --events --set-gtid-purged=OFF --no-tablespaces pharmapredict' > backups/pre-demo.sql
```

## 7. Troubleshooting

| Message or symptom | What to do |
|---|---|
| `No module named PySide6` | `pip install -r requirements.txt` with the environment active. |
| "Inventory load failed", connection refused | Start Docker and the container; check the port in `.env` (3307). |
| The Dashboard says "Database unavailable" | Same as above, then press *Refresh*. |
| `required variable MYSQL_ROOT_PASSWORD is missing` | You ran `docker compose`. Do not: see section 1. |
| The window is slow to appear | The first start loads the Qt libraries; wait a few seconds. |

## 8. Presenting the application

For a timed demonstration script with the expected figures and a checklist of every feature, see `docs/DEMO_RUNBOOK.md`.
