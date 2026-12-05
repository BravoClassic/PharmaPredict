"""Load validated workbook data into MySQL (docs/ETL_SPEC.md, sections 2 and 7).

Flow: ``build_rows`` makes the rows of every table, ``plan_load`` compares them with what the
database already holds (read only), and ``execute_load`` inserts the missing rows. The whole load
is one transaction. Rows are only ever inserted: nothing is updated or deleted.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError

from .mapping import LOAD_ORDER, SHEETS, TRANSACTION_TYPES

CHUNK_SIZE = 2000


@dataclass(frozen=True)
class Target:
    table: str
    key: tuple  # columns that identify a row
    compare: tuple  # columns compared with the database
    insert: Optional[tuple] = None  # columns written (defaults to ``compare``)
    select: Optional[str] = None  # custom SELECT returning the ``compare`` columns

    @property
    def insert_columns(self) -> tuple:
        return self.insert or self.compare


TARGETS = {t.table: t for t in [
    Target("Manufacturer", ("ManufacturerName",), ("ManufacturerName",)),
    Target(
        "Medication", ("MedicationID",),
        compare=("MedicationID", "NDCNumber", "GenericName", "Strength", "DosageForm", "Manufacturer",
                 "InventoryUOM", "PackageSize", "PackageDescription"),
        insert=("MedicationID", "NDCNumber", "GenericName", "Strength", "DosageForm", "ManufacturerID",
                "InventoryUOM", "PackageSize", "PackageDescription"),
        select=("SELECT m.MedicationID, m.NDCNumber, m.GenericName, m.Strength, m.DosageForm, "
                "f.ManufacturerName AS Manufacturer, m.InventoryUOM, m.PackageSize, m.PackageDescription "
                "FROM Medication m JOIN Manufacturer f ON f.ManufacturerID = m.ManufacturerID"),
    ),
    Target("Pharmacy", ("PharmacyID",),
           ("PharmacyID", "PharmacyName", "PharmacyType", "City", "State", "ZIPCode")),
    Target("PharmacyMedication", ("PharmacyID", "MedicationID"),
           ("PharmacyID", "MedicationID", "ReorderPoint", "TargetDaysOnHand")),
    Target("Supplier", ("SupplierID",),
           ("SupplierID", "SupplierName", "ContactName", "Phone", "Email", "City", "State",
            "SupplierType", "StandardLeadTimeDays")),
    Target("Employee", ("EmployeeID",), ("EmployeeID", "FirstName", "LastName", "Role")),
    Target("PurchaseOrder", ("PurchaseOrderID",),
           ("PurchaseOrderID", "SupplierID", "PharmacyID", "OrderedByEmployeeID", "OrderDate", "ExpectedDate")),
    Target("PurchaseOrderItem", ("POItemID",),
           ("POItemID", "PurchaseOrderID", "LineNumber", "MedicationID", "PackagesOrdered", "PackageSize", "UnitCost")),
    Target("Receipt", ("ReceiptID",),
           ("ReceiptID", "PurchaseOrderID", "ReceiptTimestamp", "ReceivedByEmployeeID")),
    Target("ReceiptItem", ("ReceiptItemID",),
           ("ReceiptItemID", "ReceiptID", "POItemID", "PurchaseOrderID", "PackagesReceived")),
    Target("InventoryBatch", ("BatchID",),
           ("BatchID", "MedicationID", "SupplierID", "PharmacyID", "ReceiptItemID", "LotNumber",
            "DateReceived", "ExpirationDate", "UnitCost")),
    Target("InventoryTransaction", ("TransactionID",),
           ("TransactionID", "BatchID", "TransactionType", "QuantityChange", "TransactionTimestamp",
            "RxNumber", "EmployeeID")),
    Target("ScenarioMetadata", ("MedicationID", "ScenarioTag"),
           ("MedicationID", "ScenarioTag", "ScenarioDescription")),
]}
assert list(TARGETS) == LOAD_ORDER


class LoadFailed(Exception):
    """The database refused part of the load. Everything was rolled back."""


class ReconciliationFailed(LoadFailed):
    """The data was loaded but does not match the workbook, so it was rolled back."""

    def __init__(self, verification):
        self.verification = verification
        super().__init__("the database does not match the workbook after the load: "
                         + "; ".join(verification.failures))


# ------------------------------------------------------------------------- rows
def _rename(record: dict, sheet: str) -> dict:
    """Workbook column names to target column names, for the columns of one sheet."""
    return {c.target: record[c.source] for c in SHEETS[sheet].columns}


def build_rows(converted: dict) -> dict[str, list[dict]]:
    """The rows to load for every table, in the order they must be inserted."""
    t = {name: df.to_dict("records") for name, df in converted.items()}
    pharmacy = t["Pharmacy_Location"][0]["Location_ID"]  # exactly one (V-23)
    receipt_order = {r["Receipt_ID"]: r["Purchase_Order_ID"] for r in t["Receipt"]}

    rows = {name: [] for name in LOAD_ORDER}
    rows["Manufacturer"] = [{"ManufacturerName": n} for n in sorted({r["Manufacturer"] for r in t["Medication"]})]

    for rec in t["Medication"]:
        row = _rename(rec, "Medication")
        row["Manufacturer"] = rec["Manufacturer"]  # the name; the id is looked up when inserting
        del row["ManufacturerID"]
        rows["Medication"].append(row)
        rows["PharmacyMedication"].append({
            "PharmacyID": pharmacy, "MedicationID": rec["Medication_ID"],
            "ReorderPoint": rec["Reorder_Point"], "TargetDaysOnHand": rec["Target_Days_On_Hand"],
        })
    rows["Pharmacy"] = [_rename(r, "Pharmacy_Location") for r in t["Pharmacy_Location"]]
    rows["Supplier"] = [_rename(r, "Supplier") for r in t["Supplier"]]
    rows["Employee"] = [_rename(r, "Employee") for r in t["Employee"]]
    rows["PurchaseOrder"] = [{**_rename(r, "Purchase_Order"), "PharmacyID": pharmacy} for r in t["Purchase_Order"]]
    rows["PurchaseOrderItem"] = [_rename(r, "Purchase_Order_Item") for r in t["Purchase_Order_Item"]]
    rows["Receipt"] = [_rename(r, "Receipt") for r in t["Receipt"]]
    rows["ReceiptItem"] = [{**_rename(r, "Receipt_Item"), "PurchaseOrderID": receipt_order[r["Receipt_ID"]]}
                           for r in t["Receipt_Item"]]
    rows["InventoryBatch"] = [_rename(r, "Inventory_Batch") for r in t["Inventory_Batch"]]
    ledger = sorted(t["Inventory_Transaction"], key=lambda r: (r["Transaction_Timestamp"], r["Transaction_ID"]))
    rows["InventoryTransaction"] = [_rename(r, "Inventory_Transaction") for r in ledger]
    rows["ScenarioMetadata"] = [_rename(r, "Scenario_Metadata") for r in t["Scenario_Metadata"]]
    return rows


# ------------------------------------------------------------------------- plan
@dataclass
class Conflict:
    table: str
    key: tuple
    differences: list  # (column, workbook value, database value)


@dataclass
class TablePlan:
    table: str
    in_workbook: int
    new: list = field(default_factory=list)
    unchanged: int = 0
    extra_in_database: int = 0
    inserted: int = 0
    conflicts: list = field(default_factory=list)


@dataclass
class Plan:
    tables: dict

    @property
    def conflicts(self) -> list:
        return [c for p in self.tables.values() for c in p.conflicts]


def _plain(text_value: str) -> str:
    """Case- and accent-insensitive form, like the database collation."""
    decomposed = unicodedata.normalize("NFKD", text_value)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _key_of(target: Target, values: dict) -> tuple:
    key = tuple(values[c] for c in target.key)
    return tuple(_plain(k) if target.table == "Manufacturer" else k for k in key)


def _existing(conn: Connection, target: Target) -> dict:
    sql = target.select or f"SELECT {', '.join(target.compare)} FROM {target.table}"
    out = {}
    for record in conn.execute(text(sql)).mappings():
        values = {c: record[c] for c in target.compare}
        out[_key_of(target, values)] = values
    return out


def check_transaction_types(conn: Connection, rows: dict) -> None:
    """The movement types come from the migration; every type in the workbook must exist."""
    known = set(conn.execute(text("SELECT TransactionType FROM TransactionType")).scalars())
    used = {r["TransactionType"] for r in rows["InventoryTransaction"]}
    missing = sorted(used - known)
    if missing:
        raise LoadFailed(f"TransactionType does not contain: {', '.join(missing)}. Run 'alembic upgrade head'.")
    unexpected = sorted(known - set(TRANSACTION_TYPES))
    if unexpected:
        raise LoadFailed(f"TransactionType has codes this import does not know: {', '.join(unexpected)}")


def plan_load(conn: Connection, rows: dict) -> Plan:
    """Compare the workbook rows with the database. Reads only."""
    check_transaction_types(conn, rows)
    plans = {}
    for name in LOAD_ORDER:
        target, wanted = TARGETS[name], rows[name]
        existing = _existing(conn, target)
        plan = TablePlan(name, in_workbook=len(wanted))
        seen = set()
        for row in wanted:
            key = _key_of(target, row)
            seen.add(key)
            if key not in existing:
                plan.new.append(row)
            elif all(row[c] == existing[key][c] for c in target.compare):
                plan.unchanged += 1
            else:
                differences = [(c, row[c], existing[key][c]) for c in target.compare if row[c] != existing[key][c]]
                plan.conflicts.append(Conflict(name, key, differences))
        plan.extra_in_database = len(set(existing) - seen)
        plans[name] = plan
    return Plan(plans)


# ------------------------------------------------------------------------- load
def _insert_sql(target: Target) -> str:
    columns = target.insert_columns
    return f"INSERT INTO {target.table} ({', '.join(columns)}) VALUES ({', '.join(':' + c for c in columns)})"


def _manufacturer_ids(conn: Connection) -> dict:
    return {_plain(n): i for n, i in conn.execute(text("SELECT ManufacturerName, ManufacturerID FROM Manufacturer"))}


def _insert_chunk(conn: Connection, target: Target, chunk: list) -> None:
    sql = _insert_sql(target)
    try:
        conn.execute(text(sql), chunk)
    except DBAPIError as exc:
        # Find the row the database refused, so the message is useful. The transaction is
        # rolled back by the caller afterwards.
        for row in chunk:
            try:
                conn.execute(text(sql), row)
            except DBAPIError as inner:
                key = ", ".join(f"{c}={row.get(c)!r}" for c in target.key)
                raise LoadFailed(f"{target.table} ({key}): {inner.orig.args[-1]}") from inner
        raise LoadFailed(f"{target.table}: {exc.orig.args[-1]}") from exc


def execute_load(conn: Connection, plan: Plan) -> None:
    """Insert the rows the plan marked as new, parents first."""
    for name in LOAD_ORDER:
        target, table_plan = TARGETS[name], plan.tables[name]
        rows = table_plan.new
        if name == "Medication":
            ids = _manufacturer_ids(conn)
            rows = [{**{k: v for k, v in r.items() if k != "Manufacturer"},
                     "ManufacturerID": ids[_plain(r["Manufacturer"])]} for r in rows]
        for start in range(0, len(rows), CHUNK_SIZE):
            _insert_chunk(conn, target, rows[start:start + CHUNK_SIZE])
        table_plan.inserted = len(rows)


@dataclass
class LoadResult:
    plan: Plan
    applied: bool  # False for a dry run or when there are conflicts
    verification: object = None  # the reconciliation, when one was requested


def load(engine: Engine, rows: dict, dry_run: bool = False, verify=None) -> LoadResult:
    """Plan and, unless this is a dry run or there are conflicts, load in one transaction.

    ``verify(conn, plan)`` runs inside the transaction after the rows are inserted. It returns an
    object with ``ok`` and ``failures``; when it is not ok the whole load is rolled back.
    """
    if dry_run:
        with engine.connect() as conn:
            return LoadResult(plan_load(conn, rows), applied=False)
    with engine.begin() as conn:  # commits at the end, rolls back on any exception
        plan = plan_load(conn, rows)
        if plan.conflicts:
            return LoadResult(plan, applied=False)
        execute_load(conn, plan)
        verification = verify(conn, plan) if verify else None
        if verification is not None and not verification.ok:
            raise ReconciliationFailed(verification)
    return LoadResult(plan, applied=True, verification=verification)
