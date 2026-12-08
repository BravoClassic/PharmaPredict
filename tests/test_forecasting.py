from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from sklearn.dummy import DummyRegressor

from app.forecasting import (BASELINE, HORIZONS, build_examples, prepare_panel,
    temporal_splits, metrics, reorder_advice, run_forecast)


@pytest.fixture
def sample():
    dates = pd.date_range("2016-01-01", periods=240)
    history = pd.DataFrame([
        {"medication_id": mid, "date": d, "units": float(base + i % 7)}
        for mid, base in [("A", 3), ("B", 10)]
        for i, d in enumerate(dates)
    ])
    stock = {mid: {"name": mid, "usable": 25, "on_order": 5, "package_size": 10}
             for mid in ("A", "B")}
    return prepare_panel(history, dates[0], dates[-1], stock), stock


def test_missing_days_and_aggregation(sample):
    panel, stock = sample
    raw = panel.drop(index=20)
    result = prepare_panel(pd.concat([raw, raw.iloc[[0]]]), panel.date.min(), panel.date.max(), stock)
    assert result.iloc[20].units == 0
    assert result.iloc[0].units == 2 * raw.iloc[0].units
    assert len(result) == len(panel)


def test_features_and_target_are_causal(sample):
    panel, _ = sample
    rows = build_examples(panel)
    origin = panel.date.min() + pd.Timedelta(days=40)
    chosen = rows[(rows.medication_id == "A") & (rows.origin == origin) & (rows.horizon == 7)].iloc[0]
    a = panel[panel.medication_id == "A"]
    assert chosen.target == a.loc[(a.date > origin) & (a.date <= origin + pd.Timedelta(days=7)), "units"].sum()
    assert chosen.mean30 == a.loc[(a.date <= origin) & (a.date > origin - pd.Timedelta(days=30)), "units"].mean()
    edited = panel.copy()
    edited.loc[edited.date > origin, "units"] += 100
    new = build_examples(edited)
    changed = new[(new.medication_id == "A") & (new.origin == origin) & (new.horizon == 7)].iloc[0]
    assert changed.mean30 == chosen.mean30
    assert changed.target == chosen.target + 700


def test_purged_temporal_partitions(sample):
    panel, _ = sample
    train, val, test = temporal_splits(build_examples(panel), panel.date.max())
    assert train.target_end.max() <= val.origin.min()
    assert val.target_end.max() <= test.origin.min()
    assert test.target_end.max() <= panel.date.max()
    assert set(test.horizon) == set(HORIZONS)


def test_metrics_and_package_rounding():
    assert metrics([0, 0], [1, 2])["wape"] is None
    assert metrics([2, 2], [1, 3])["wape"] == .5
    r = reorder_advice(90, 70, 100, 25, 6, 10)
    assert r == {"risk": "High", "reorder_packages": 7, "reorder_units": 70}
    assert reorder_advice(5, 1, 10, 100, 0, 10)["reorder_packages"] == 0


def test_end_to_end_and_baseline_fallback(sample):
    panel, stock = sample
    result = run_forecast(panel, stock, model_factory=lambda: ({"Dummy": DummyRegressor()}, {}))
    assert len(result["forecasts"]) == 6
    for row in result["forecasts"]:
        assert 0 <= row["lower"] <= row["prediction"] <= row["upper"]
        assert row["reorder_packages"] >= 0
        assert row["reorder_units"] % 10 == 0
        assert np.isfinite(row["prediction"])
    for h in HORIZONS:
        e = result["evaluation"][str(h)]
        assert BASELINE in e["models"] and "Dummy" in e["models"]
        assert 0 <= e["interval_coverage"] <= 1
    baseline = run_forecast(panel, stock, model_factory=lambda: ({}, {"optional": "missing"}))
    assert all(r["model"] == BASELINE for r in baseline["forecasts"])


def test_short_history_rejected(sample):
    panel, stock = sample
    with pytest.raises(ValueError, match="complete days"):
        prepare_panel(panel, panel.date.min(), panel.date.min() + pd.Timedelta(days=20), stock)
