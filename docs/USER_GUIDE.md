# PharmaPredict user guide (DEP-03)

How to start the desktop application and use its seven screens. For a first installation of the database see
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
| Dashboard | Key figures, two charts and the advisory alerts. | No |
| Inventory | Stock, reorder point, value and earliest expiration of each medication. | No |
| Medications | Search the catalog; the lots of the selected medication, with status. | No |
| Dispense | FEFO list of lots and dispensing by prescription. | **Yes**, after a confirmation |
| Adjustment | A signed change to one lot. | **Yes**, after a confirmation |
| Purchasing & Receiving | Create a purchase order and receive it against its line. | **Yes**, after a confirmation |
| Reports | Low stock, expiring lots, valuation, transaction history, filter and CSV export. | No |

## 4. Common tasks

**Dispense.** Open Dispense, type a medication ID (for example MED008), press *Show FEFO*, set the quantity, type a
prescription number and press *Confirm & dispense*. Check the dialog and answer *Yes*. The FEFO list shows only lots with
stock that have not expired, earliest expiration first. A request larger than the stock is refused and nothing is posted.

**Adjust a lot.** Copy a batch ID from the FEFO list or from Medications. Open Adjustment, enter the batch, a positive or
negative quantity and the employee, and confirm. A change that would make the balance negative is refused.

**Order and receive.** In Purchasing & Receiving create a one-line order (medication, packages, unit cost). The screen
returns the order ID and the line ID. Receive against that exact line with a new lot number and a future expiration date.
Ordered stock is not available until it is received. A receipt cannot exceed the packages ordered.

**Reports.** Press a report button, type in *Filter rows* to narrow it, and press *Export CSV* to save what is shown.

## 5. Important: writes are permanent

The ledger cannot be edited or deleted. A mistake is corrected with an adjustment. Before a rehearsal, back up the database
and restore it afterwards (`docs/DB_INSTALL_BACKUP_RECOVERY.md`, sections 4 and 5.1):

```bash
mkdir -p backups
docker exec pharmapredict-mysql sh -c 'mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers --events --set-gtid-purged=OFF --no-tablespaces pharmapredict' > backups/pre-demo.sql
```

## 6. Troubleshooting

| Message or symptom | What to do |
|---|---|
| `No module named PySide6` | `pip install -r requirements.txt` with the environment active. |
| "Inventory load failed", connection refused | Start Docker and the container; check the port in `.env` (3307). |
| The Dashboard says "Database unavailable" | Same as above, then press *Refresh*. |
| `required variable MYSQL_ROOT_PASSWORD is missing` | You ran `docker compose`. Do not: see section 1. |
| The window is slow to appear | The first start loads the Qt libraries; wait a few seconds. |
