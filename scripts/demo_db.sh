#!/bin/sh
# Back up, restore or reset the demonstration database (the MySQL container of this project).
#
#   scripts/demo_db.sh backup [FILE]    save the database (default: backups/pre-demo.sql)
#   scripts/demo_db.sh restore [FILE]   put the saved copy back: everything done since the backup is lost
#   scripts/demo_db.sh reset            rebuild from the migrations and the workbook (about 40 seconds)
#   scripts/demo_db.sh status           show the size of the ledger and the inventory value
#
# Why: every dispense, adjustment, order and receipt written by the application is permanent (the ledger cannot be
# edited), so after a rehearsal the database no longer holds the original data. Restore it before the real demonstration.
# The administrator password stays inside the container; it is never typed or printed here.
set -eu
CONTAINER="${MYSQL_CONTAINER:-pharmapredict-mysql}"
DB="${MYSQL_DATABASE:-pharmapredict}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FILE_DEFAULT="$ROOT/backups/pre-demo.sql"
PY="${PYTHON:-$ROOT/.venv/bin/python}"

# Run a command inside the container, hide only the harmless password warning, and keep the real exit status.
in_container() { docker exec -i "$CONTAINER" sh -c "$1 2>/tmp/demo_db.err; rc=\$?; grep -v 'Using a password' /tmp/demo_db.err >&2 || true; exit \$rc"; }
ROOT_MYSQL='mysql -uroot -p"$MYSQL_ROOT_PASSWORD"'
recreate() { printf 'DROP DATABASE IF EXISTS %s; CREATE DATABASE %s CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;\n' "$DB" "$DB" | in_container "$ROOT_MYSQL"; }

case "${1:-}" in
  backup)
    file="${2:-$FILE_DEFAULT}"; mkdir -p "$(dirname "$file")"
    in_container 'mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers --events --set-gtid-purged=OFF --no-tablespaces '"$DB" > "$file.tmp"
    grep -q "CREATE TABLE" "$file.tmp" || { rm -f "$file.tmp"; echo "The backup is empty or incomplete; nothing was saved."; exit 1; }
    mv "$file.tmp" "$file"; echo "Backup written to $file ($(wc -c < "$file" | tr -d ' ') bytes)" ;;
  restore)
    file="${2:-$FILE_DEFAULT}"
    [ -s "$file" ] && grep -q "CREATE TABLE" "$file" || { echo "No valid backup at $file. Make one with: scripts/demo_db.sh backup"; exit 1; }
    recreate   # only reached when the backup file looks valid
    in_container "$ROOT_MYSQL $DB" < "$file"
    echo "Restored from $file"; "$0" status ;;
  reset)
    recreate
    (cd "$ROOT" && "$PY" -m alembic upgrade head && "$PY" scripts/import_workbook.py --workbook data/Hinkle_Pharmacy_Synthetic_Dataset.xlsx | grep RESULT)
    "$0" status ;;
  status)
    printf "SELECT CONCAT('ledger rows: ', COUNT(*)) FROM InventoryTransaction;\nSELECT CONCAT('inventory value: ', ROUND(SUM(InventoryValue),4)) FROM vw_inventory_summary;\n" | in_container "$ROOT_MYSQL -N $DB" ;;
  *) sed -n '2,10p' "$0"; exit 1 ;;
esac
