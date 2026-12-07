"""The evidence script (DOC-02) runs on the loaded database and every refusal it demonstrates is real."""
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from sql_evidence import collect  # noqa: E402


@pytest.fixture
def reference(reference_engine):
    with reference_engine.connect() as conn:
        yield conn
        conn.rollback()


@pytest.fixture
def items(reference):
    found = collect(reference)
    reference.rollback()
    return {i["key"]: i for i in found}


def test_every_demonstration_that_must_be_refused_is_refused(items):
    refused = [i for i in items.values() if i["refused"]]
    assert {i["key"] for i in refused} == {"R3", "R4", "R4c", "R9"}
    assert all(i["all_refused"] for i in refused), [i["key"] for i in refused if not i["all_refused"]]


def test_the_balance_view_agrees_with_the_ledger_and_no_stock_column_exists(items):
    lots, disagree, stored = items["R1b"]["rows"][0]
    assert (int(lots), int(disagree), stored) == (504, 0, "(none)")


def test_no_expired_or_empty_lot_is_in_the_fefo_queue(items):
    assert items["R5b"]["rows"][0][1] == "0"


def test_the_dispense_demonstration_spans_two_lots_and_leaves_no_trace(reference, items):
    assert len(items["R5c"]["rows"]) == 2
    assert reference.scalar(text("SELECT COUNT(*) FROM InventoryTransaction WHERE RxNumber = 'RXDEMO'")) == 0
