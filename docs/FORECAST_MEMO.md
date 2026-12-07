# Forecast feasibility memo (AN-01)

**Question.** Is there enough dispensing history to build a demand forecast, and what is the simplest baseline?

**Answer.** The history is enough for a **baseline**, not for a seasonal model. A forecast beyond a moving average is not
justified by this data and is not part of the prototype.

## What the data holds

- Daily dispensing of 60 medications from 2015-10-19 to 2016-11-07: **93,197 movements, 92,629 of them dispenses**.
- That is **12 complete months** (2015-11 to 2016-10). The first and last months are partial.
- A seasonal pattern appears only once. Azithromycin peaks in January 2016 (1,122 units against a 12-month average of about
  676) and albuterol rises towards autumn (`docs/DATA_VALIDATION.md`). A seasonal model needs at least two full cycles to
  tell a season from a one-off, and the data holds one.

## Method

A chronological back-test with no look-ahead: for each of the four test months (July to October 2016) the forecast uses only
earlier months. Two baselines are compared: repeat the last month, and average the last three months. The error is the
weighted absolute percentage error (sum of absolute errors over sum of actual units). The code is
`scripts/forecast_baseline.py`; the result below comes from running it on the loaded database.

| Series | Last month | 3-month average |
|---|---|---|
| All 60 medications | 10.1% | 9.5% |
| MED012, azithromycin (seasonal scenario) | 23.6% | 32.2% |
| MED028, albuterol (seasonal scenario) | 13.1% | 12.6% |

## Reading the result

- For the pharmacy as a whole a three-month average is wrong by about 10%, which is usable for a reorder suggestion.
- For a strongly seasonal medication the averages lag the season (error of 24% to 32% for azithromycin) and a seasonal
  term would help, but one cycle is not enough to estimate it.
- The current reorder suggestion (`vw_reorder_suggestion`) already uses the average daily usage of the last 30 days, which
  is the same idea as these baselines.

## Decision

1. Keep the 30-day average as the baseline of the reorder suggestion.
2. Do not add a statistical model to the prototype. Revisit it when at least two years of real history exist.
3. Any future model must be validated chronologically, as above, and its suggestions must still need human approval.

Limits: the data are synthetic, and the test covers only four months.
