# Database installation, seed, backup and recovery (DEP-02)

This guide completes `docs/LOCAL_SETUP.md`. It covers what that guide does not: how to prove that an
installation is correct, how the data are seeded and re-seeded, how to back the database up, and how to
recover it. Every procedure here was run on the real database (MySQL 8.4.13 in Docker, 93,197 ledger
movements). The results are in section 7.

## 1. Clean installation

Start from nothing. The first three steps are the same as in `docs/LOCAL_SETUP.md`.

```bash
cp .env.example .env                      # then replace both REPLACE_ME passwords
docker compose up -d                      # MySQL 8.4 with the application user and the empty database
python -m alembic upgrade head            # builds all 14 tables, the views, the triggers and the routines
python scripts/import_workbook.py --workbook data/Hinkle_Pharmacy_Synthetic_Dataset.xlsx
```

Do not build the database from `db/schema.sql`. That file is the readable reference. The migrations are
the installer, and a test (`tests/db/test_migrations.py`) proves that both produce the same database.

## 2. Seed

The database has two kinds of starting data.

| Data | Where it comes from | When it appears |
|---|---|---|
| Movement types (7 rows of `TransactionType`) | Migration `0001` | With `alembic upgrade head` |
| Everything else (95,157 rows) | The synthetic workbook, through `scripts/import_workbook.py` | With the import |

The seed is deterministic. The importer checks the whole workbook first, inserts parents before children in
one transaction, and compares the database with the workbook before it commits. It never deletes or
updates. Running it again changes nothing and prints `NOTHING TO DO`. If a row already exists with different
values, it stops and reports the difference.

To preview without writing, add `--dry-run`. To keep a reconciliation report, add `--report FILE`.

## 3. Check that an installation is correct

Run these four checks after any installation or restore.

```bash
python -m alembic current                 # must print 0009 (head)
python scripts/import_workbook.py --workbook data/Hinkle_Pharmacy_Synthetic_Dataset.xlsx --dry-run
python -m pytest tests/db -q              # needs the database; skipped tests mean it was not found
python scripts/sql_evidence.py            # every refusal it demonstrates must say "all refused"
```

Compare these numbers with the loaded database:

| Check | Expected |
|---|---|
| Tables, views, triggers, routines | 14 tables, 15 views, 7 triggers, 3 routines |
| Ledger movements, lots, receipt items | 93,197 / 504 / 380 |
| Sum of all lot balances | 514,016 |
| Total inventory value | 504,943.6995 |
| Lots in the FEFO queue | 108 |

## 4. Back up

The script `scripts/demo_db.sh` wraps the commands below for the demonstration database (`backup`, `restore`, `reset`, `status`).

Use `mysqldump` with these options. They matter.

| Option | Why |
|---|---|
| `--single-transaction` | Takes a consistent copy without blocking the application. |
| `--routines --triggers --events` | The business rules live in triggers and routines. A dump without them restores a database that accepts invalid data. |
| `--set-gtid-purged=OFF`, `--no-tablespaces` | Makes the file restorable by a normal account on a normal server. |

Backup with the Docker setup. The administrator password stays inside the container and never appears on
the command line:

```bash
mkdir -p backups
docker exec pharmapredict-mysql sh -c 'mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" \
  --single-transaction --routines --triggers --events --set-gtid-purged=OFF --no-tablespaces \
  pharmapredict' > backups/pharmapredict-$(date +%Y%m%d-%H%M).sql
```

Backup with your own MySQL server (use an account that has the `SELECT`, `SHOW VIEW`, `TRIGGER`,
`EVENT` and `LOCK TABLES` privileges, and let `mysqldump` ask for the password):

```bash
mysqldump -h HOST -P PORT -u ADMIN_USER -p --single-transaction --routines --triggers --events \
  --set-gtid-purged=OFF --no-tablespaces pharmapredict > backups/pharmapredict-$(date +%Y%m%d-%H%M).sql
```

Good practice:

- Back up before every migration, every import and every release demonstration.
- Keep at least the last three copies, and keep one copy on another machine.
- The `backups/` folder is ignored by Git. Never commit a backup: it contains every row of the database.

## 5. Recover

First decide what happened.

| Situation | Action |
|---|---|
| The database is lost or damaged and you have a backup | Section 5.1. This is the only way to get back movements that the application posted after the import. |
| The database is lost and you have no backup | Section 5.2. You recover the workbook data only. Anything the application posted is lost. |
| You only want to check that a backup works | Section 5.1 with a scratch database name. |

### 5.1 Restore from a backup

```bash
# 1. Create an empty database (a scratch name first, if you are only testing)
docker exec pharmapredict-mysql sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -e \
  "DROP DATABASE IF EXISTS pharmapredict; CREATE DATABASE pharmapredict CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"'

# 2. Load the backup
docker exec -i pharmapredict-mysql sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" pharmapredict' < backups/FILE.sql

# 3. Check the installation (section 3)
```

The dump contains the tables, data, views, triggers and routines, so no migration is needed afterwards.
The `alembic_version` table is restored too, so the next `alembic upgrade head` knows where it stands.

Warning: `DROP DATABASE` deletes the current data. Restore into a scratch name first when you are unsure.

### 5.2 Rebuild from nothing

```bash
docker compose down -v                    # deletes the data volume: a clean start
docker compose up -d
python -m alembic upgrade head
python scripts/import_workbook.py --workbook data/Hinkle_Pharmacy_Synthetic_Dataset.xlsx
```

## 6. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Error 1419 when creating the trigger | The server must start with `--log-bin-trust-function-creators=1` (already set in `docker-compose.yml`). |
| `port is already allocated` | Another MySQL uses the port. Set `MYSQL_PORT` in `.env` to a free port. |
| Error 1410 on `GRANT` | The application user cannot create users. Create scratch databases and grants as the administrator. |
| Restore finishes but a rule is missing | The backup was taken without `--routines --triggers`. Take a new one with all the options of section 4. |
| The import says `CONFLICT` | A row exists with other values. The message names the table, key and column. Fix the cause. Do not delete rows to make the import pass. |
| `DB tests skipped` | The tests found no MySQL or no schema. Run the installation again and check `.env`. |

For a production account, give the application only `SELECT` and `INSERT` on `InventoryTransaction`:
triggers cannot stop `TRUNCATE` or `DROP`.

## 7. Verification results

Run on 2026-12-06 against the real database.

**Backup and restore.** A backup of 8.0 MB (8,029,037 bytes) was taken in under one second and restored into
an empty scratch database in about one second. The two databases were then compared.

| Measure | Original | Restored |
|---|---|---|
| Tables / views / triggers / routines | 15 / 15 / 7 / 3 (including `alembic_version`) | 15 / 15 / 7 / 3 |
| Alembic version | 0009 | 0009 |
| Ledger movements / lots / receipt items | 93,197 / 504 / 380 | 93,197 / 504 / 380 |
| Sum of lot balances | 514,016 | 514,016 |
| Total inventory value | 504,943.6995 | 504,943.6995 |
| FEFO queue lots | 108 | 108 |
| Edit of a ledger movement | refused (append-only) | refused (append-only) |

**Clean installation and repeat.** A new empty database was built from the migrations (about one second),
loaded with the workbook (30 seconds: `LOADED. 95,157 row(s) inserted and reconciled with the workbook`), and
loaded again (4 seconds: `NOTHING TO DO`). Its counts, balance total (514,016) and inventory value
(504,943.6995) equal those of the original database. Both scratch databases were dropped afterwards.
