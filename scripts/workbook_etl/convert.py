"""Cell conversions (C-1 to C-5 of docs/ETL_SPEC.md) and the cell-level checks.

``convert_sheet`` turns one worksheet into clean Python values and reports the problems it
finds (V-10 to V-14, W-02). Empty cells become ``None``.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal
from numbers import Integral, Real

import pandas as pd

from .mapping import DATE, DATETIME, INT, MONEY, TEXT, Col, Sheet
from .report import Report

MONEY_PLACES = Decimal("0.0001")


def is_missing(value) -> bool:
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def to_text(value):
    """C-1: trimmed text; an empty result is NULL. Whole numbers keep no trailing '.0'."""
    if is_missing(value):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    return text or None


def to_int(value):
    """C-2: a whole number, or a number without a fraction."""
    if isinstance(value, bool):
        raise ValueError("a yes/no value where a whole number is expected")
    if isinstance(value, Integral):
        return int(value)
    if isinstance(value, Real):
        if float(value).is_integer():
            return int(value)
        raise ValueError("the number has a fraction")
    raise ValueError("text where a whole number is expected")


def to_money(value):
    """C-3: shortest decimal form, rounded half up to 4 places. Returns (value, was_rounded)."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("text where a number is expected")
    if isinstance(value, Integral):
        exact = Decimal(int(value))
    else:
        number = float(value)
        if number != number or number in (float("inf"), float("-inf")):
            raise ValueError("not a finite number")
        exact = Decimal(repr(number))
    rounded = exact.quantize(MONEY_PLACES, rounding=ROUND_HALF_UP)
    return rounded, rounded != exact


def to_date(value):
    """C-4: a date; a date-and-time is accepted only at midnight."""
    if isinstance(value, datetime):
        if value.time() != time(0):
            raise ValueError("the value has a time of day, but a date is expected")
        return value.date()
    if isinstance(value, date):
        return value
    raise ValueError("not a date")


def to_datetime(value):
    """C-5: kept to the second, no time-zone conversion."""
    if isinstance(value, datetime):
        return value.replace(microsecond=0)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    raise ValueError("not a date and time")


def convert_value(col: Col, raw):
    """Returns (value, error, rounded). ``error`` is a message when the value is unusable."""
    if is_missing(raw):
        return None, None, False
    try:
        if col.kind == TEXT:
            return to_text(raw), None, False
        if col.kind == INT:
            return to_int(raw), None, False
        if col.kind == MONEY:
            value, rounded = to_money(raw)
            return value, None, rounded
        if col.kind == DATE:
            return to_date(raw), None, False
        if col.kind == DATETIME:
            return to_datetime(raw), None, False
    except ValueError as exc:
        return None, str(exc), False
    raise AssertionError(f"unknown kind {col.kind}")


def check_value(report: Report, sheet: str, row: int, col: Col, value, raw) -> None:
    """V-11, V-13 and V-14 for a value that converted without errors."""
    if col.kind == TEXT:
        if col.max_len is not None and len(value) > col.max_len:
            report.add("V-11", sheet, row, col.source, value,
                       f"{len(value)} characters; the column holds at most {col.max_len}")
        if col.domain is not None and value not in col.domain:
            report.add("V-14", sheet, row, col.source, value,
                       f"not one of: {', '.join(col.domain)}")
        if col.pattern is not None and not re.fullmatch(col.pattern, value):
            report.add("V-14", sheet, row, col.source, value, "not a two-letter code")
    elif col.kind in (INT, MONEY):
        if col.gt is not None and not value > col.gt:
            report.add("V-13", sheet, row, col.source, value, f"must be greater than {col.gt}")
        if col.ge is not None and not value >= col.ge:
            report.add("V-13", sheet, row, col.source, value, f"must be {col.ge} or more")
        if col.ne is not None and value == col.ne:
            report.add("V-13", sheet, row, col.source, value, f"must not be {col.ne}")


def convert_sheet(sheet: Sheet, df: pd.DataFrame, report: Report) -> pd.DataFrame:
    """Convert every mapped column of ``df``. The result has the workbook column names plus
    ``_row``, the Excel row number of each record."""
    out = {"_row": [position + 2 for position in range(len(df))]}
    for col in sheet.columns:
        values = []
        for position, raw in enumerate(df[col.source].tolist()):
            row = position + 2
            value, error, rounded = convert_value(col, raw)
            if error:
                report.add("V-12", sheet.name, row, col.source, raw, error)
            elif rounded:
                report.add("W-02", sheet.name, row, col.source, raw, "rounded to 4 decimals")
            if value is None:
                if col.required and not error:
                    report.add("V-10", sheet.name, row, col.source, "", "required value is empty")
            else:
                check_value(report, sheet.name, row, col, value, raw)
            values.append(value)
        out[col.source] = values
    return pd.DataFrame(out, dtype=object)
