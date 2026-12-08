# Advanced forecasting — independent portfolio extension

This optional extension is on feature/advanced-ml-forecasting, not the submitted academic main branch.

## Run
Use your existing MySQL database and workbook import. No schema migration or extra tables are needed.
Activate the virtual environment and run pip install -r requirements.txt, then python -m app.
Choose **Analytics > Advanced demand forecasting > Train / refresh forecasts**.
Select a medication and a 7-, 14- or 30-day horizon. Compare held-out metrics and export CSV.

On macOS, LightGBM and XGBoost can require libomp (brew install libomp).
If an optional model cannot import, the dialog reports it and compares remaining models.
Random Forest and the moving-average baseline remain available when scikit-learn is installed.

## Method
Daily dispense units are aggregated by pharmacy and medication. Missing days inside the observed
period are zero-filled; first and last calendar days are excluded as potentially partial.
Forecasts start on the next day after the final complete history day; the stock snapshot may be
one day newer. This is a historical synthetic-data demo, not a live forecast for today's date.
The model pools medication histories and predicts total units directly at each of three horizons.
Lag, rolling mean, variation, zero-day share, trend and calendar features only use observed history.
The last 120 days are split into 60-day validation and 60-day test periods, with weekly forecast
origins and purged training/validation labels across boundaries. Selection is per horizon on
validation MAE, equivalent to WAPE ranking on identical observations. Test results are not used
to select models. The selected model is refit on all known targets for the final forecast.
The intervals use normalized empirical validation residual quantiles (10th and 90th percentiles);
held-out coverage is reported. They are not guaranteed calibrated probabilities. Test windows
overlap within partitions. No claim is made that annual seasonality can be estimated reliably.
The existing monthly forecast memo is a different evaluation protocol; compare the new models
against the horizon-matched baseline, not against that memo's 9.5% monthly WAPE.

## Inventory advice
Stockout risk is qualitative: high if usable stock is below the lower estimate, moderate if
below the upper estimate, otherwise low. This excludes inbound stock and is not a probability.
Advisory packages cover the upper demand estimate minus usable stock and valid outstanding
orders, rounded up to the package size. This assumes orders arrive and ignores future expiry,
delivery uncertainty, cost optimization, and stockout-censored demand. No orders or inventory
movements are written. Predictions are regenerated on demand; models are not persisted.

## Tests
python -m pytest tests/test_forecasting.py -q
python -m pytest -q
A successful test run is distinct from demonstrating improved accuracy on the actual workbook.
The repository excludes that workbook; actual model scores must be generated locally using it.
