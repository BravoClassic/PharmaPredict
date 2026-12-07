# Traceability register (PM-01)

Maps what the instructor asks for, the business rules and the 54 tasks of the work plan to the artifacts that satisfy them.

## 1. Instructor requirements (CISC 520 guidelines)

| Requirement | Artifact |
|---|---|
| Phase II A, summary | `docs/report/PharmaPredict_Phase_II_Report.docx`, section A |
| Phase II B, entities, attributes, identifiers, E-R model | Phase II report, section B (Tables B-1 to B-5, Figures B-1 and B-2) |
| Phase II C, relational model, keys, constraints, normalization, metadata | Phase II report, section C and Appendix A |
| Phase II D, plan with Gantt | Phase II report, section D |
| Phase II E, performance appraisal, signed | Phase II report, section E (percentages and signatures pending) |
| Phase III A, summary of Phases I and II | `docs/report/PharmaPredict_Phase_III_Report.docx`, section A |
| Phase III B, refined logical and physical models | Phase III report, section B |
| Phase III C, tables implemented, populated, application with forms, reports, queries, menus, screenshots | Phase III report, section C; `db/migrations`; `scripts/import_workbook.py`; `app/`; `docs/img/ui` |
| Phase III D, prototype functionality shown in class | Phase III report, section D; `docs/DEMO_RUNBOOK.md`; `docs/report/PharmaPredict_Phase_III_Presentation.pptx` |
| Cover, table of contents, executive summary, submission letter in every report | Phase I, II and III Word files in `docs/report` |
| Presentation, every member presents | Phase III presentation (two presenters, 45 minutes) |

## 2. Business rules

| Rule | Database mechanism | Test | Application |
|---|---|---|---|
| Balance is the sum of signed movements | `vw_batch_balance`, no stock column | `test_stock_rules`, `test_importer` | Inventory, Dashboard |
| Opening lots may lack a receipt | nullable `ReceiptItemID` | `test_unique_keys`, `test_scenarios` | Medications (lots) |
| Order lines belong to one order; receipts match lines | composite foreign keys, receiving triggers | `test_composite_keys`, `test_receiving_rules` | Purchasing & Receiving |
| Movements are atomic, never negative, audited | movement trigger, append-only triggers | `test_movement_safety`, `test_ledger_immutability` | Dispense, Adjustment, Reports (history) |
| FEFO excludes expired and empty lots | `vw_fefo_queue`, `sp_dispense_fefo` | `test_fefo`, `test_usable_stock` | Dispense |
| Package units are not mixed with inventory units | `PackageSize`, receipt movement rule | `test_receiving_rules` | Purchasing & Receiving |
| Suggestions need human approval | read-only views and services | `test_reporting_views`, `test_mvp_services` | confirmation dialogs; Dashboard alerts |
| Scenario metadata are test fixtures | separate table, read by no stock view | `test_scenarios` | not shown |

## 3. Tasks of the work plan

| Task | Deliverable | Where | Status |
|---|---|---|---|
| DB-01 | ERD discrepancy log | docs/ERD_AUDIT.md | Done |
| DATA-01 | Data profile report | docs/DATA_PROFILE.md | Done |
| DB-02 | Versioned logical ERD | docs/LOGICAL_MODEL.md | Done |
| PM-01 | Traceability register | docs/TRACEABILITY.md | Done |
| ARCH-01 | Architecture decision record | docs/ARCHITECTURE.md | Done |
| BE-01 | Service contract specifications | docs/SERVICE_CONTRACTS.md | Done |
| UI-01 | Wireframe set | docs/img/ui (screens as built) | Not done as wireframes; the built screens replace them |
| UI-02 | Launchable desktop shell | app/gui.py, app/ui/main_window.py | Done |
| UI-03 | Clickable UI prototype | the working application | Done (superseded by the real screens) |
| DB-03 | schema.sql / migration | db/schema.sql, db/migrations (0001-0009) | Done |
| DB-04 | DDL constraint suite + dictionary | tests/db/test_*_keys.py, test_check_constraints.py, docs/DATA_DICTIONARY.md | Done |
| DB-05 | Alembic migration + setup guide | db/migrations, docs/LOCAL_SETUP.md | Done (a second person has not repeated the installation) |
| BE-02 | Connection & session layer | app/db.py | Done |
| BE-03 | Repository modules | app/repositories.py, app/catalog.py | Done |
| BE-04 | Stock balance service | app/services.py, app/repositories.py | Done |
| UI-04 | Catalog forms | app/ui/dashboard.py (CatalogPage) | Done (read-only search and list) |
| UI-05 | Inventory screens | app/ui/main_window.py (InventoryPage), CatalogPage | Done |
| UI-06 | UI service adapter layer | - | Not done: the UI calls the services directly |
| DATA-02 | ETL mapping specification | docs/ETL_SPEC.md | Done |
| DATA-03 | Import script + reconciliation report | scripts/import_workbook.py, docs/IMPORT_REPORT.md | Done |
| DB-06 | Stock rules / SQL views | db/migrations 0002-0006, tests/db/test_stock_rules.py, test_fefo.py | Done |
| BE-05 | Inventory write services | app/services.py, app/adjustments.py | Done (run_with_retry is used only by the dispense command) |
| BE-06 | Expiry/FEFO service | app/services.py, app/reporting.py | Done |
| BE-07 | Purchasing service methods | app/purchasing.py | Done |
| UI-07 | PO/receipt screens | app/ui/procurement.py | Partial: create and receive, no screen to edit or list orders |
| UI-08 | Stock movement forms | app/ui/main_window.py (DispensePage, AdjustmentPage) | Done |
| UI-09 | Working vertical slice | the dispense flow | Done |
| DB-07 | SQL views/report queries | db/migrations 0007-0008, tests/db/test_reporting_views.py | Done |
| TEST-01 | DB test suite | tests/db/test_movement_safety.py | Done |
| DATA-04 | Validation evidence | docs/DATA_VALIDATION.md, tests/db/test_scenarios.py | Done |
| BE-08 | Reorder service | app/reporting.py (reorder_recommendations) | Done |
| BE-09 | Report services | app/reporting.py, vw_inventory_turnover | Done |
| BE-10 | Advisory service + guardrails | app/reporting.py (AdvisoryService), confirmation dialogs in app/ui | Done |
| UI-10 | Operational dashboard | app/ui/dashboard.py (DashboardPage) | Done |
| UI-11 | Recommendation UI | Dashboard alerts, Reports > Low stock | Partial: no priority workflow or action from the alert |
| UI-12 | Reports UI | app/ui/main_window.py (ReportsPage) | Done (filter and CSV export) |
| TEST-02 | ETL & scenario tests | tests/db/test_importer_edges.py | Done |
| DB-08 | EXPLAIN and benchmark notes | docs/PERFORMANCE.md, migration 0009 | Done |
| DOC-01 | Phase II C + revised B | docs/report/PharmaPredict_Phase_II_Report.docx | Done |
| TEST-03 | Automated integration suite | tests/db/test_backend_integration.py, test_mvp_services.py | Partial: each path is tested, no single import-to-audit test |
| AN-01 | Forecast feasibility memo / baseline | docs/FORECAST_MEMO.md, scripts/forecast_baseline.py | Done |
| BE-11 | Application audit + error handling | ledger audit trail, error dialogs in app/ui | Partial: no application log |
| TEST-04 | UI test evidence | docs/UI_TEST_EVIDENCE.md, tests/db/test_catalog_dashboard.py | Done (interactive writes by hand) |
| UI-13 | Polished UI | error dialogs in app/ui | Partial |
| DEP-01 | Test build + launch report | docs/LAUNCH_REPORT.md | Done on one machine |
| DOC-02 | ERD + query/screenshots appendix | docs/SQL_EVIDENCE.md, docs/report/PharmaPredict_Appendices_B_C.docx | Done |
| DEP-02 | SQL setup and recovery guide | docs/DB_INSTALL_BACKUP_RECOVERY.md | Done |
| TEST-05 | Signed DB acceptance log | docs/ACCEPTANCE_LOG.md, docs/FINAL_RECONCILIATION.md | Done (signatures pending) |
| DOC-03 | Unified report + submission letter | docs/report: Phase I, II and III reports | Partial: three phase reports, no single merged document |
| PM-02 | Demonstration script | docs/DEMO_RUNBOOK.md | Done |
| TEST-06 | Release acceptance checklist | docs/RELEASE_ACCEPTANCE_CHECKLIST.md | Done (signatures pending) |
| DEP-03 | Installable app + user guide | docs/USER_GUIDE.md | Partial: guide done, no installer |
| DOC-04 | Presentation slides | docs/report/PharmaPredict_Phase_III_Presentation.pptx | Done (to rehearse) |
| PM-03 | Rehearsal report + demo backup | docs/REHEARSAL_REPORT.md | Template: the rehearsal has not been done |

Summary: 44 of 54 tasks are done, 10 are partial, not done or waiting for a person (see the status column).
