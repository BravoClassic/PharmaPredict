# Release acceptance checklist (TEST-06)

Release: final prototype for the presentation of 2026-12-08. Branch `task/daniel-db-data` (database and application merged).
Criterion: no unresolved critical defect, and every acceptance case below passes.

"Auto" means an automated test or script proves it on the loaded database. "Hand" means a person must do it on the
screen during the rehearsal (`docs/REHEARSAL_REPORT.md`).

| # | Acceptance case | Evidence | How | Result |
|---|---|---|---|---|
| AC-01 | Stock of a lot equals the sum of its movements; no stock column | `docs/SQL_EVIDENCE.md` R1, R1b; `test_stock_rules` | Auto | PASS |
| AC-02 | A dispense takes lots in FEFO order across lots | `test_fefo`, `test_backend_integration` | Auto | PASS |
| AC-03 | A dispense larger than the stock is refused and writes nothing | `test_fefo`, `test_movement_safety` | Auto | PASS |
| AC-04 | Expired and empty lots are never offered or used | `test_fefo`, `test_usable_stock`; SQL_EVIDENCE R5b | Auto | PASS |
| AC-05 | The ledger cannot be edited or deleted | `test_ledger_immutability`; SQL_EVIDENCE R4c | Auto | PASS |
| AC-06 | A purchase order can be received in parts, creating one lot per received line | `test_mvp_services` | Auto | PASS |
| AC-07 | A receipt cannot exceed the packages ordered, nor point to another order | `test_receiving_rules`, `test_composite_keys`; SQL_EVIDENCE R3 | Auto | PASS |
| AC-08 | An adjustment posts a signed movement and refuses a negative balance | `test_mvp_services`, `test_movement_safety` | Auto | PASS |
| AC-09 | Low-stock, expiring, valuation and history reports agree with the SQL views | `test_mvp_services`, `test_reporting_views` | Auto | PASS |
| AC-10 | A report can be filtered and exported to CSV | `test_catalog_dashboard` (filter); export | Auto and Hand | PASS (filter); export to confirm by hand |
| AC-11 | Dispense, adjustment, order and receipt ask for confirmation before writing | code review of `app/ui`; runbook steps 3 to 5 | Hand | To confirm in the rehearsal |
| AC-12 | The advisory service does not post movements or orders | `test_catalog_dashboard` (alerts), `test_mvp_services` | Auto | PASS |
| AC-13 | The import is repeatable and reconciles with the workbook | `docs/FINAL_RECONCILIATION.md`; `test_importer`, `test_importer_edges` | Auto | PASS |
| AC-14 | A backup restores to an identical database | `docs/DB_INSTALL_BACKUP_RECOVERY.md`, section 7 | Hand, recorded | PASS |
| AC-15 | The dashboard figures agree with the reconciled data | `test_catalog_dashboard` | Auto | PASS |
| AC-16 | The catalog search finds by ID, name or manufacturer and shows the lots | `test_catalog_dashboard` | Auto | PASS |
| AC-19 | Every screen has a hint and every button and field a tooltip; the catalog sends a medication to Dispense and a lot to Adjustment | `test_catalog_dashboard` | Auto | PASS |
| AC-17 | The application starts, and the command line works as a fallback | `docs/LAUNCH_REPORT.md`; `scripts/demo_smoke.py` | Auto and Hand | PASS on the development machine |
| AC-18 | The whole test suite passes | `python -m pytest -q`: 405 passed | Auto | PASS |

## Defects

| Severity | Description | State |
|---|---|---|
| Critical | none known | |
| Medium | The monthly chart of the Dashboard showed no month labels. | Fixed: it is now a line chart with a date axis (Oct 15 to Nov 16) |
| Medium | No application log, no user accounts, no storage of approvals (`docs/report` Phase III, section D.2). | Accepted, listed as limits |
| Low | `run_with_retry` is used by the dispense command only. | Accepted |

## Sign-off

| Role | Name | Signature | Date |
|---|---|---|---|
| Tested by | Daniel Cardona | DC | 12/062026 |
| Reviewed by | Dare Akinpelu | DA | 12/062026 |
