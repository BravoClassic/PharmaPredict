# Local setup

Backup, restore and installation checks: see `docs/DB_INSTALL_BACKUP_RECOVERY.md`.

How to get a working PharmaPredict database on your machine, starting from nothing. The steps
below were run end to end on a clean machine state: a fresh MySQL server, the migration, and the
full test suite.

## What you need

- **Docker Desktop** (recommended). It runs MySQL for you. If you already run your own MySQL,
  see [Using your own MySQL server](#using-your-own-mysql-server).
- **Python 3.11 or newer**.
- The synthetic workbook is only needed for the data profile and the import (see step 7).

## 1. Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 2. Configure the connection

```bash
cp .env.example .env
```

Edit `.env` and replace both `REPLACE_ME` values with passwords of your choice:

| Variable | Meaning |
|---|---|
| `MYSQL_PASSWORD` | Password of the application user (`MYSQL_USERNAME`). |
| `MYSQL_ROOT_PASSWORD` | Administrator password. Only `docker-compose.yml` uses it, to create the server. |
| `MYSQL_PORT` | Port on your machine. Use `3307` or another free port if `3306` is taken (for example by a MySQL installed on your computer). |

`.env` is ignored by Git. Never commit it.

## 3. Start MySQL

```bash
docker compose up -d --wait
```

The first run creates the `pharmapredict` database and the application user, and starts the
server with `--log-bin-trust-function-creators=1`. That option is required: without it MySQL 8
does not let a non-administrator user create the stock-movement trigger (error 1419).

## 4. Create the schema

```bash
alembic upgrade head
alembic current
```

`alembic current` must print `0001 (head)`. The migration creates the 14 tables, their keys and
constraints, the 8 views, the stock-movement trigger and the 7 transaction types.

## 5. Check that everything works

```bash
python -m pytest
```

All tests should pass. The database tests in `tests/db/` build throw-away databases named
`pharmapredict_mig_*` and leave your data untouched. If MySQL is not reachable, they are skipped
instead of failing.

## 6. Day-to-day use

```bash
docker compose up -d --wait     # start the database
docker compose down             # stop it; the data is kept
docker compose down -v          # stop it and delete all data (clean start)
```

To rebuild the schema from zero: `docker compose down -v`, then steps 3 and 4 again.

## 7. The workbook

Copy the workbook into `data/`. Git ignores everything there except `.gitkeep`.

```bash
python scripts/profile_workbook.py --workbook data/Hinkle_Pharmacy_Synthetic_Dataset.xlsx
```

This reads the workbook and writes `docs/DATA_PROFILE.md`. It does not touch the database.

To check the workbook against the import rules (`docs/ETL_SPEC.md`) before loading it:

```bash
python scripts/validate_workbook.py --workbook data/Hinkle_Pharmacy_Synthetic_Dataset.xlsx
```

It also reads only. `ACCEPTED` means the workbook can be loaded; `REJECTED` lists every problem with its sheet, Excel row and column.

### Load the workbook into the database

```bash
python scripts/import_workbook.py --workbook data/Hinkle_Pharmacy_Synthetic_Dataset.xlsx --dry-run
python scripts/import_workbook.py --workbook data/Hinkle_Pharmacy_Synthetic_Dataset.xlsx
```

The first command checks and plans without writing anything. The second loads (about 25 seconds for
95,157 rows). The rules are in `docs/ETL_SPEC.md`; in short:

- It **validates everything first**. One problem and nothing is loaded.
- It loads in **one transaction**, and before committing it compares the database with the workbook
  (row counts, the 20 foreign keys, ledger totals, the balance of every lot, stock value). If anything
  differs, it rolls back.
- It is **safe to repeat**: it inserts only what is missing, never deletes or updates. A second run
  prints `NOTHING TO DO`.
- A row that already exists **with different values** stops the load (`CONFLICT`) and shows the difference.
- Add `--report docs/IMPORT_REPORT.md` to write the reconciliation report. The report for the current
  workbook is already in the repository.

To load again from nothing: `docker compose down -v` and the setup steps, or `alembic downgrade base`
followed by `alembic upgrade head`.

## Changing the schema

Migrations are immutable once shared. Never edit `db/migrations/versions/0001_baseline_schema.py`.

1. `alembic revision -m "short description"` creates a new file in `db/migrations/versions/`.
2. Write the change with `op.get_bind().exec_driver_sql("...")` (one statement per call, so no
   `DELIMITER` is needed), and the reverse in `downgrade()`.
3. Update `db/schema.sql` so it equals the result of all migrations. The test
   `tests/db/test_migrations.py` fails if they differ.
4. Add `COMMENT` clauses to any new table or column, then regenerate the documents:
   `python scripts/generate_data_dictionary.py`.
5. Run `python -m pytest`.

## Using your own MySQL server

You need MySQL 8.4 (8.0.19 or newer works for the schema), with the settings of `.env`.

1. Create the database and the application user, with all privileges on that database:

   ```sql
   CREATE DATABASE pharmapredict CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
   CREATE USER 'pharmapredict_user'@'%' IDENTIFIED BY '<password>';
   GRANT ALL PRIVILEGES ON pharmapredict.* TO 'pharmapredict_user'@'%';
   ```

2. Allow the trigger to be created. Either start the server with
   `--log-bin-trust-function-creators=1`, run `SET GLOBAL log_bin_trust_function_creators = 1;`
   (it is lost on restart), or run the migration as an administrator.
3. Optional, for the migration tests:
   ``GRANT ALL PRIVILEGES ON `pharmapredict\_%`.* TO 'pharmapredict_user'@'%';``
   Without it those two tests are skipped.
4. Run steps 4 and 5 above.

If you loaded `db/schema.sql` by hand instead of running the migration, tell Alembic that the
schema is already in place with `alembic stamp head`.

`db/schema.sql` is the readable reference for the whole schema. It can also be loaded directly with
`mysql -u root -p < db/schema.sql`, but the migration is the supported way.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `You do not have the SUPER privilege and binary logging is enabled` (error 1419) | The server was not started with `--log-bin-trust-function-creators=1`. Use `docker compose`, or see step 2 above. |
| `port is already allocated` or `address already in use` | Another MySQL uses that port. Set a free `MYSQL_PORT` in `.env` and run `docker compose up -d --wait` again. |
| `'cryptography' package is required for sha256_password or caching_sha2_password` | Run `pip install cryptography`. It can appear after the server restarts, because the server forgets cached passwords. |
| Database tests are all skipped | MySQL is not running or `.env` is wrong. Check `docker compose ps` and the values in `.env`. |
| `RESULT: REJECTED` when importing | The workbook breaks a rule. The output lists each problem with its sheet, Excel row and column; add `--issues-csv issues.csv` for the full list. |
| `RESULT: CONFLICT` when importing | The database already has a row with the same key and different values. The output shows both values. Nothing was loaded. |
| `Access denied` | `MYSQL_PASSWORD` in `.env` differs from the one the server was created with. Run `docker compose down -v` and start again. |

## What is implemented

- MySQL schema (logical model v1.0): tables, keys, constraints, views, trigger and table comments.
- Alembic baseline migration, with downgrade, and a test that keeps it equal to `db/schema.sql`.
- Append-only, concurrency-safe stock ledger, receiving rules, FEFO queue, an atomic FEFO dispense procedure and usable-stock reporting and the reporting views for purchase order status, on-order units, reorder suggestions and turnover (migrations `0002` to `0009`; index and query timings are in `docs/PERFORMANCE.md`).
- The backend runs against the database (`python -m app stock`, `fefo MED008`, `dispense ...`), with integration tests in `tests/db/test_backend_integration.py`.
- Constraint test suite (`tests/db/`) and the generated data dictionary (`docs/DATA_DICTIONARY.md`).
- Workbook profile (`scripts/profile_workbook.py`) and workbook validator (`scripts/validate_workbook.py`).
- Repeatable workbook import with a reconciliation report (`scripts/import_workbook.py`,
  `docs/IMPORT_REPORT.md`). The database holds the full synthetic data set.

Not yet implemented: stock consistency routines and FEFO tests (DB-06, TEST-01), the backend
services and the desktop application.
