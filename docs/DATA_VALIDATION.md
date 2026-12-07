# Data validation evidence: relationships, opening/receipt split and demo scenarios (DATA-04)

Scope: the workbook as loaded in MySQL (alembic `0008`), checked with the automated tests in
`tests/db/test_scenarios.py` (they read the loaded data and are skipped when it is not there) and with
the reconciliation that runs inside every import (`docs/IMPORT_REPORT.md`).

## 1. Source relationships

Every import compares the database with the workbook before it commits (row counts per sheet, every foreign
key, ledger totals, the balance of every lot and the stock value). The last real run is in
`docs/IMPORT_REPORT.md`; a second run reports "NOTHING TO DO". In addition, the database itself refuses any
row whose foreign key, composite key or receiving chain is wrong (`tests/db/test_foreign_keys.py`,
`test_composite_keys.py`, `test_receiving_rules.py`).

## 2. Opening and receipt split

| Check | Result | Test |
|---|---|---|
| Lots by origin | 124 opening lots (no receipt item), 380 received lots | `test_opening_and_received_lots_split_as_in_the_source` |
| Opening movements | 124 `OPENING_BALANCE` rows, one per opening lot, 1,348,586 units | `test_every_lot_has_exactly_the_movement_of_its_origin` |
| Receipt movements | 380 `RECEIPT` rows, one per received lot, 3,942,102 units | same |
| Receipt items | every one created exactly one lot | `test_every_receipt_item_created_one_lot_...` |
| Coverage | all 60 medications have an opening lot | same |

The nullable link from a lot to its receipt item (invariant 2) is therefore used by exactly the opening lots.

## 3. Demo scenarios

Scenario metadata are synthetic test fixtures, not operating stock (invariant 8). Each tag was traced to the
data with the statement of its description that can be checked.

| Tag | Medication | Statement checked | Result |
|---|---|---|---|
| LOW_STOCK_WITH_REPLENISHMENT | MED012 | usable stock below the reorder point, an order in flight | 144 vs 150; 1,800 units on order |
| LOW_STOCK_WITH_REPLENISHMENT | MED040 | same | 630 vs 1,210; 13,100 on order |
| HIGH_VALUE_BACKORDER_LOW_STOCK | MED033 | below the reorder point, partly received open order, about 25% of packages shipped since 10 Oct | 111 vs 148; `POI000361` PARTIAL (15 of 61); 24.6% shipped after 10 Oct, 100% before |
| DEAD_STOCK | MED047 | no demand after 30 Apr, one lot written off, last lot expires 20 Jan 2017 | last dispense 2016-04-30; 1 `EXPIRATION`; 17,780 units in the lot expiring 2017-01-20 |
| OVERSTOCK_EXPIRY_RISK | MED050 | about 700 days of supply at opening, a lot written off in June, a lot that cannot be dispensed before it expires | 14,701 units over 21 a day = 700 days; `EXPIRATION` on 2016-06-30; 2,190 units, 13 days left at 15 a day |
| PACKAGE_SIZE_REVIEW | MED048 | only 1,000-unit bottles, one bottle outlasts the 60-day target | package size 1,000 on every line; 1,000 / 13 a day = 77 days |
| SEASONAL_DEMAND | MED012 | winter peak, about +40% in January | peak month is January 2016 (1,122 units), +66% over the 12-month average |
| SEASONAL_DEMAND | MED028 | September peak | **see V-2** |

### Differences between a description and the data

| ID | Description says | Data holds | Decision |
|---|---|---|---|
| V-1 | MED050: a lot expires on 30 Nov 2016 | the lot expires on **20 Nov 2016** (2,190 units) | The data wins; the scenario still holds (the lot cannot be dispensed in time). Report to the dataset owner; no data change. |
| V-2 | MED028: demand peaks in September | peak is **October 2016** (283 units); September (224) is above August (219) but below July (255) | The data wins; demand does rise towards autumn. Reports and forecasts must not assume a September peak. |
| V-3 | MED033: backordered balance due 21 Nov | no such date is stored; the open order's expected date is 2016-10-28 | The schema has no back-order date. Left as description text only. |

## 4. What the scenarios mean for the application

Under the source rule (usable stock plus valid on-order units at or below the reorder point) none of the three
low-stock scenarios needs a new order, because each already has one in flight. So `vw_low_stock` is empty at the
reference time, which is correct but shows nothing in a demo. Migration `0008` adds `BelowReorderPoint` to
`vw_reorder_suggestion` (usable stock alone at or below the reorder point). With the loaded data it flags exactly
MED012, MED033 and MED040, each with `NeedsReorder = 0`: "low, but replenishment on its way".
