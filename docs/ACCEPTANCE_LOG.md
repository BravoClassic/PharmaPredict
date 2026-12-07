# Database acceptance log (TEST-05)

| | |
|---|---|
| Date | 2026-12-06 |
| Branch and base commit | `task/daniel-db-data` after merging the application branch (`644c6c1`), plus the changes listed in section 6 |
| Database | MySQL 8.4.13, schema `pharmapredict`, Alembic revision `0009` |
| Data | Synthetic workbook `Hinkle_Pharmacy_Synthetic_Dataset.xlsx` (SHA-256 `adf1a668...16ba8`) |
| Prepared by | Daniel Cardona, database and data engineering lead |
| Reviewer | Dare Akinpelu |

Acceptance criterion of TEST-05: **counts, reference integrity and business rules all green.**

## 1. Counts

Source: `docs/FINAL_RECONCILIATION.md`, produced by `python scripts/import_workbook.py --report`. Every expected value is
computed from the workbook.

| Check | Expected | Found | Result |
|---|---|---|---|
| Rows per table (13 tables) | 95,157 in total | 95,157 | PASS |
| Ledger rows by movement type (7 types), rows and quantity | equal to the workbook | equal | PASS |
| Balance of each of the 504 lots equals the workbook ledger sum | 504 equal | 504 equal, 0 different | PASS |
| Total inventory value | 504,943.6995 | 504,943.6995 | PASS |
| Lots by origin, opening / received | 124 / 380 | 124 / 380 | PASS |
| Reference clock equals the latest movement | 2016-11-07 20:55:35 | 2016-11-07 20:55:35 | PASS |
| Importing again | no changes | `NOTHING TO DO` | PASS |

## 2. Reference integrity

| Check | Expected | Found | Result |
|---|---|---|---|
| Foreign keys checked for orphan rows (all 20) | 0 orphans each | 0 orphans each | PASS |
| Lots with a negative balance | 0 | 0 | PASS |
| Received lots whose medication, supplier, date and cost differ from their purchase chain | 0 | 0 (refused by trigger; checked by the importer rules V-33) | PASS |
| Receipt items that did not create exactly one lot | 0 | 0 (`tests/db/test_scenarios.py`) | PASS |

## 3. Business rules

Each rule is demonstrated on the real data in `docs/SQL_EVIDENCE.md` and covered by automated tests.

| Rule | Evidence | Tests | Result |
|---|---|---|---|
| R1 Balance of a lot is the sum of its signed movements; no stock column | SQL_EVIDENCE R1, R1b | `test_stock_rules`, `test_importer`, `test_sql_evidence` | PASS |
| R2 Opening lots may have no receipt link | R2: 124 opening lots, none with a link | `test_unique_keys`, `test_scenarios` | PASS |
| R3 A received item matches an order line of its own order | R3: both attempts refused | `test_composite_keys`, `test_receiving_rules` | PASS |
| R4 Movements are atomic, reject negative balances and leave an audit trail | R4, R4b, R4c | `test_stock_rules`, `test_movement_safety`, `test_ledger_immutability` | PASS |
| R5 FEFO excludes expired and empty lots | R5, R5b, R5c: 108 eligible lots, 0 expired or empty | `test_fefo`, `test_usable_stock` | PASS |
| R6 Package units are not mixed with inventory units | R6: 380 receipts, quantity equals packages times size | `test_receiving_rules` | PASS |
| R7 System suggestions need human approval | R7: the view only proposes | `test_reporting_views` | **PARTIAL**: the database never executes a suggestion, but it cannot enforce an approval step. The application layer must (Phase III). |
| R8 Scenario metadata are not operating stock | R8: 0 views read `ScenarioMetadata` | `test_scenarios` | PASS |

## 4. Automated test suite

| Run | Result |
|---|---|
| `python -m pytest -q` with MySQL, on the merged branch (database and application) | **405 passed** in 55 s (also after a rehearsal changed the demonstration database) |
| Same, with no MySQL server available | 94 passed, 300 skipped, 0 failed |
| Reverse and repeated runs of the concurrency tests during earlier tasks | stable |

Tests are skipped, never failed, when no MySQL server exists. The continuous-integration workflow of the application
branch starts MySQL 8.4, so all of them run on every push.

## 5. Acceptance criteria of the database tasks

| Task | Criterion in `docs/WORK_BREAKDOWN.csv` | Evidence | Result |
|---|---|---|---|
| DATA-01 | All sheets and the dictionary checked for keys, nulls and dates | `docs/DATA_PROFILE.md` | PASS |
| DB-01 | All 14 entities reviewed; inferred fields flagged | `docs/ERD_AUDIT.md` (26 items) | PASS |
| DB-02 | Opening lots, units, composite keys and balance semantics documented | `docs/LOGICAL_MODEL.md` | PASS |
| DB-03 | All tables create from a clean database | `db/schema.sql`, migrations `0001` to `0009`; `test_migrations` | PASS |
| DB-04 | PK, FK, UQ and positive checks tested; fields documented | `tests/db/test_*_keys.py`, `test_check_constraints.py`; `docs/DATA_DICTIONARY.md` | PASS |
| DB-05 | Another member initializes a clean schema locally | `docs/LOCAL_SETUP.md`; clean install repeated in `docs/DB_INSTALL_BACKUP_RECOVERY.md` section 7 | PASS (not yet repeated by a second person) |
| DATA-02 | Parent-first order, conversions, rejects and assumptions defined | `docs/ETL_SPEC.md` | PASS |
| DATA-03 | Idempotent imports; row counts and FK checks reported | `docs/IMPORT_REPORT.md`, `docs/FINAL_RECONCILIATION.md` | PASS |
| DB-06 | Underflow prevented; FEFO excludes expired and empty lots | `test_stock_rules`, `test_fefo`, `test_usable_stock` | PASS |
| DB-07 | Verified values for seeded examples with unit costs | `tests/db/test_reporting_views.py` (hand-computed values) | PASS |
| TEST-01 | Concurrent and invalid movements reject safely | `test_movement_safety`, `test_stock_rules`, `test_fefo` | PASS |
| DATA-04 | Opening/receipt splits and scenario tags traceable | `docs/DATA_VALIDATION.md`, `tests/db/test_scenarios.py` | PASS (three description mismatches recorded as D-26) |
| TEST-02 | Duplicate import, malformed row and rollback tests pass | `tests/db/test_importer_edges.py` | PASS |
| DB-08 | Core queries profiled on the full ledger | `docs/PERFORMANCE.md`, `docs/PERFORMANCE_EXPLAIN.md` | PASS |
| DOC-01 | 3NF rationale, PK/FK, data types, table metadata complete | `docs/report/PharmaPredict_Phase_II_Report.docx` sections B and C, Appendix A (checked against the live database) | PASS |
| DOC-02 | Every core requirement has demonstration evidence | `docs/SQL_EVIDENCE.md`, `scripts/sql_evidence.py` | PASS (text captures; no screenshots) |
| DEP-02 | Clean installation and re-import repeatable | `docs/DB_INSTALL_BACKUP_RECOVERY.md` | PASS |
| TEST-05 | Counts, reference integrity and business rules all green | this log | PASS, with the open items below |

## 6. Files added by DOC-02, DEP-02 and TEST-05

`scripts/sql_evidence.py`, `tests/db/test_sql_evidence.py`, `docs/SQL_EVIDENCE.md`,
`docs/DB_INSTALL_BACKUP_RECOVERY.md`, `docs/FINAL_RECONCILIATION.md`, `docs/ACCEPTANCE_LOG.md`, and small edits to
`.gitignore` and `docs/LOCAL_SETUP.md`.

## 7. Open items (known, not blocking)

1. **R7, human approval,** belongs to the application layer (Phase III).
2. **Decisions D-01, D-05, D-12 and D-24** were applied and documented but not confirmed one by one by the team.
3. **CI now starts MySQL 8.4** (workflow of the application branch), so the database tests run on every push.
4. **Backend follow-ups (BE-05, BE-07):** the purchasing service was checked by the merged integration tests; `run_with_retry`
   (`docs/BACKEND_IMPACT_NOTES.md` item 6) is still used only by the dispense command, not by every write service.
5. **Scenario descriptions** differ from the data in three places (V-1 to V-3, `docs/DATA_VALIDATION.md`). Tell the dataset owner.
6. **`vw_low_stock` is empty** with this data because the three low medications each have an order in flight. The
   alert for the demo is `BelowReorderPoint` in `vw_reorder_suggestion`.
7. **Screenshots** of forms and reports are not part of this log; they belong to the interface track.
8. **No second person** has repeated the clean installation yet.

## 8. Sign-off

The database is accepted for Phase III when the reviewer confirms the sections above.

| Role | Name | Signature | Date |
|---|---|---|---|
| Prepared by | Daniel Cardona | DC | 12/06/2026 |
| Reviewed by | Dare Akinpelu | DA | 12/06/2026 |
