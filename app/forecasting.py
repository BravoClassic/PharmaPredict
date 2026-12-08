"""Read-only pooled medication demand forecasting with leakage-safe temporal splits."""
from __future__ import annotations

from dataclasses import dataclass
from math import ceil

import numpy as np
import pandas as pd

HORIZONS = (7, 14, 30)
BASELINE = "30-day moving average"
FEATURES = ["med_code", "horizon", "dow", "month_sin", "month_cos",
            "lag0", "lag7", "lag14", "lag28", "mean7", "mean14",
            "mean30", "std30", "zero30", "trend"]
MIN_DAYS = 180


def prepare_panel(history: pd.DataFrame, start, end, medication_ids) -> pd.DataFrame:
    """Aggregate duplicates and zero-fill days inside the known observation period only."""
    start, end = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
    ids = sorted(set(map(str, medication_ids)))
    if not ids or (end - start).days + 1 < MIN_DAYS:
        raise ValueError(f"At least {MIN_DAYS} complete days and one medication are required.")
    raw = history[["medication_id", "date", "units"]].copy()
    raw["medication_id"] = raw["medication_id"].astype(str)
    raw["date"] = pd.to_datetime(raw["date"]).dt.normalize()
    raw["units"] = pd.to_numeric(raw["units"], errors="raise").astype(float)
    if not np.isfinite(raw["units"]).all() or (raw["units"] < 0).any():
        raise ValueError("Dispensed quantities must be finite and nonnegative.")
    raw = raw[raw.medication_id.isin(ids) & raw.date.between(start, end)]
    if raw.empty:
        raise ValueError("No dispensing observations in the requested period.")
    idx = pd.MultiIndex.from_product([ids, pd.date_range(start, end)], names=["medication_id", "date"])
    return raw.groupby(["medication_id", "date"])["units"].sum().reindex(idx, fill_value=0).rename("units").reset_index()


def build_examples(panel: pd.DataFrame) -> pd.DataFrame:
    """Origin t is the end of an observed day; all features use dates <= t.
    Targets sum t+1 through t+h, never including the origin day.
    """
    parts = []
    for code, (mid, group) in enumerate(panel.groupby("medication_id", sort=True)):
        g = group.sort_values("date").reset_index(drop=True)
        y = g["units"].astype(float)
        f = pd.DataFrame({"medication_id": mid, "origin": g.date, "med_code": code,
                          "dow": g.date.dt.dayofweek,
                          "month_sin": np.sin(2 * np.pi * g.date.dt.month / 12),
                          "month_cos": np.cos(2 * np.pi * g.date.dt.month / 12)})
        for lag in (0, 7, 14, 28):
            f[f"lag{lag}"] = y.shift(lag)
        for w in (7, 14, 30):
            f[f"mean{w}"] = y.rolling(w).mean()
        f["std30"] = y.rolling(30).std(ddof=0)
        f["zero30"] = y.eq(0).rolling(30).mean()
        f["trend"] = f["mean7"] - f["mean30"]
        for h in HORIZONS:
            x = f.assign(horizon=h, target_end=g.date + pd.to_timedelta(h, unit="D"),
                         target=y.rolling(h).sum().shift(-h))
            x["baseline"] = x["mean30"] * h
            parts.append(x.dropna(subset=FEATURES))
    return pd.concat(parts, ignore_index=True)


def temporal_splits(rows: pd.DataFrame, end):
    """Disjoint target windows across partitions; weekly validation/test origins.
    Overlap within a partition is allowed and reported, not independent observations.
    """
    end = pd.Timestamp(end)
    val_start = end - pd.Timedelta(days=120)
    test_start = end - pd.Timedelta(days=60)
    known = rows[rows.target.notna()]
    train = known[known.target_end <= val_start]
    val = known[(known.origin >= val_start) & (known.target_end <= test_start)
                & ((known.origin - val_start).dt.days % 7 == 0)]
    test = known[(known.origin >= test_start) & (known.target_end <= end)
                 & ((known.origin - test_start).dt.days % 7 == 0)]
    if train.empty or val.empty or test.empty:
        raise ValueError("Insufficient complete history for chronological validation.")
    return train, val, test


def metrics(actual, prediction) -> dict:
    a, p = np.asarray(actual, dtype=float), np.asarray(prediction, dtype=float)
    err = a - p
    denominator = float(np.abs(a).sum())
    return {"wape": float(np.abs(err).sum() / denominator) if denominator else None,
            "mae": float(np.abs(err).mean()), "rmse": float(np.sqrt(np.square(err).mean())),
            "n": len(a)}


def estimators():
    """Bounded CPU budget and deterministic settings; optional models are explicitly reported."""
    from sklearn.ensemble import RandomForestRegressor
    models = {"Random Forest": RandomForestRegressor(n_estimators=80, max_depth=12,
              min_samples_leaf=5, random_state=42, n_jobs=2)}
    unavailable = {}
    try:
        from xgboost import XGBRegressor
        models["XGBoost"] = XGBRegressor(n_estimators=160, max_depth=5,
            learning_rate=.06, subsample=.85, colsample_bytree=.85,
            objective="reg:squarederror", tree_method="hist", random_state=42, n_jobs=2)
    except (ImportError, OSError) as exc:
        unavailable["XGBoost"] = str(exc)
    try:
        from lightgbm import LGBMRegressor
        models["LightGBM"] = LGBMRegressor(n_estimators=160, num_leaves=24,
            learning_rate=.06, random_state=42, n_jobs=2, verbosity=-1)
    except (ImportError, OSError) as exc:
        unavailable["LightGBM"] = str(exc)
    return models, unavailable


def predict(model, rows):
    if model is None:
        return rows.baseline.to_numpy(dtype=float)
    # Learn daily-equivalent units so 30-day labels do not dominate the pooled objective.
    return np.maximum(0, model.predict(rows[FEATURES]) * rows.horizon.to_numpy())


def fit(model, rows):
    model.fit(rows[FEATURES], rows.target / rows.horizon)
    return model


def scale(rows):
    return np.maximum(rows.baseline.to_numpy(dtype=float), 1.0)


def interval(pred, rows, residuals):
    """Empirical central 80% residual interval, not a guaranteed confidence interval."""
    lo, hi = np.quantile(residuals, [.1, .9])
    return np.maximum(0, pred + min(0., lo) * scale(rows)), pred + max(0., hi) * scale(rows)


def reorder_advice(prediction, lower, upper, usable, on_order, package_size):
    """Conservative horizon coverage, advisory only; incoming delivery is assumed."""
    if package_size <= 0 or min(usable, on_order) < 0:
        raise ValueError("Invalid stock or package size")
    risk = "High" if usable < lower else "Moderate" if usable < upper else "Low"
    packages = ceil(max(0., upper - usable - on_order) / package_size)
    return {"risk": risk, "reorder_packages": packages, "reorder_units": packages * package_size}


def run_forecast(panel, stock, *, model_factory=estimators) -> dict:
    """Select per horizon on validation only; report untouched test, then refit selected models."""
    from sklearn.base import clone

    rows = build_examples(panel)
    end = panel.date.max()
    train, val, test = temporal_splits(rows, end)
    prototypes, unavailable = model_factory()
    fitted = {BASELINE: None}
    for name, model in prototypes.items():
        fitted[name] = fit(clone(model), train)
    val_preds = {name: predict(m, val) for name, m in fitted.items()}
    validation, selected, calibration = {}, {}, {}
    for h in HORIZONS:
        mask = val.horizon.to_numpy() == h
        actual = val.target.to_numpy()[mask]
        validation[str(h)] = {name: metrics(actual, p[mask]) for name, p in val_preds.items()}
        # Prefer baseline on ties; same target set means MAE ranking equals WAPE ranking.
        selected[h] = min(validation[str(h)], key=lambda n: validation[str(h)][n]["mae"])
        calibration[h] = (actual - val_preds[selected[h]][mask]) / scale(val.loc[mask])
    # Test remains unseen by model selection AND fitting. All candidates use identical origins.
    test_preds = {name: predict(m, test) for name, m in fitted.items()}
    evaluation = {}
    for h in HORIZONS:
        mask = test.horizon.to_numpy() == h
        subset = test.loc[mask]
        actual = subset.target.to_numpy()
        name = selected[h]
        p = test_preds[name][mask]
        lo, hi = interval(p, subset, calibration[h])
        evaluation[str(h)] = {"selected": name, "models": {
            n: metrics(actual, pred[mask]) for n, pred in test_preds.items()},
            "interval_coverage": float(np.mean((actual >= lo) & (actual <= hi)))}
    full = rows[rows.target.notna() & (rows.target_end <= end)]
    final = {name: None if name == BASELINE else fit(clone(prototypes[name]), full)
             for name in set(selected.values())}
    latest = rows[rows.origin == end]
    output = []
    for h in HORIZONS:
        subset = latest[latest.horizon == h]
        name = selected[h]
        p = predict(final[name], subset)
        lo, hi = interval(p, subset, calibration[h])
        for (_, row), point, lower, upper in zip(subset.iterrows(), p, lo, hi):
            mid = str(row.medication_id)
            s = stock[mid]
            # The interval is historical residual-based; it does not model supply or future expirations.
            advice = reorder_advice(point, lower, upper, int(s["usable"]), int(s["on_order"]), int(s["package_size"]))
            output.append({"medication_id": mid, "name": str(s["name"]), "horizon": h,
                           "model": name, "prediction": float(point), "lower": float(lower),
                           "upper": float(upper), "baseline": float(row.baseline),
                           "usable": int(s["usable"]), "on_order": int(s["on_order"]),
                           **advice})
    return {"as_of": str(end.date()), "start": str(panel.date.min().date()),
            "medications": int(panel.medication_id.nunique()),
            "validation": validation, "evaluation": evaluation, "forecasts": output,
            "split": {"train_target_end": str(train.target_end.max().date()),
                      "validation_origin_start": str(val.origin.min().date()),
                      "test_origin_start": str(test.origin.min().date()),
                      "test_target_end": str(test.target_end.max().date())},
            "unavailable_models": unavailable}


def load_snapshot(factory, pharmacy_id="LOC001"):
    """Read one consistent MySQL snapshot using the existing ledger and reporting views."""
    from sqlalchemy import text
    from app.db import session_scope
    with session_scope(factory) as session:
        clock = session.scalar(text("SELECT AsOfTimestamp FROM vw_reference_clock"))
        first = session.scalar(text("""SELECT MIN(TransactionTimestamp) FROM vw_transaction_detail
            WHERE PharmacyID=:p"""), {"p": pharmacy_id})
        if first is None or clock is None:
            raise ValueError("The pharmacy has no transaction history. Import the workbook first.")
        # Exclude partial boundary days; forecasts start after the last complete day.
        start = pd.Timestamp(first).normalize() + pd.Timedelta(days=1)
        end = pd.Timestamp(clock).normalize() - pd.Timedelta(days=1)
        result = session.execute(text("""SELECT MedicationID, DATE(TransactionTimestamp) AS day,
               -SUM(QuantityChange) AS units FROM vw_transaction_detail
               WHERE PharmacyID=:p AND TransactionType='DISPENSE'
               AND TransactionTimestamp >= :start AND TransactionTimestamp < :stop
               GROUP BY MedicationID, DATE(TransactionTimestamp)"""),
               {"p": pharmacy_id, "start": start.to_pydatetime(),
                "stop": (end + pd.Timedelta(days=1)).to_pydatetime()})
        history = pd.DataFrame(result.fetchall(), columns=["medication_id", "date", "units"])
        stock_rows = session.execute(text("""SELECT MedicationID, DisplayName, UsableQuantity,
                UnitsOnOrder, PackageSize FROM vw_reorder_suggestion WHERE PharmacyID=:p"""),
                {"p": pharmacy_id}).mappings()
        stock = {str(r["MedicationID"]): {"name": r["DisplayName"], "usable": r["UsableQuantity"],
                 "on_order": r["UnitsOnOrder"], "package_size": r["PackageSize"]} for r in stock_rows}
    return prepare_panel(history, start, end, stock), stock, str(clock)


def forecast_from_database(factory, pharmacy_id="LOC001"):
    panel, stock, clock = load_snapshot(factory, pharmacy_id)
    result = run_forecast(panel, stock)
    result["stock_as_of"] = clock
    result["pharmacy_id"] = pharmacy_id
    return result
