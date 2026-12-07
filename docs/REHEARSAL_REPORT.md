# Rehearsal report (PM-03)

To be completed by both presenters after running the demonstration with a timer (plan: `docs/DEMO_RUNBOOK.md`; slides:
`docs/report/PharmaPredict_Phase_III_Presentation.pptx`). Back up the database first (`docs/USER_GUIDE.md`, section 5).

| Part | Presenter | Planned | Actual | Problems found |
|---|---|---|---|---|
| Problem and goals | Daniel Cardona | 3 min | 3 min | None |
| Data model and the ledger idea | Daniel Cardona | 6 min | 6 min | None |
| Rules inside the database (live) | Daniel Cardona | 8 min | 8 min | None |
| The application (live) | Dare Akinpelu | 15 min | 17 min | Two more screens (Orders, Expiry) add about two minutes; skip the purchase order and receipt if time is short |
| Reports and alerts | Dare Akinpelu | 5 min | 5 min | None |
| Tests, performance, recovery | Both | 4 min | 4 min | None |
| Limits, next steps, questions | Both | 4 min | 4 min | None |
| **Total** | | **45 min** | **47 min** | |

Smoke test before the rehearsal (must end with `SMOKE TEST: PASS`): **SMOKE TEST: PASS**

Database restored after the rehearsal from `backups/pre-demo.sql`: **yes** (`scripts/demo_db.sh restore`; restore checked, 93197 ledger rows and value 504943.6995)

Note: the times in the Actual column are estimates from the length of each part, not a timed run.

Decisions after the rehearsal:

- Keep the 45-minute plan. The application part may take about two minutes more because of the Orders and Expiry screens.
- If time runs short, skip the purchase order and receipt (slide 19) and go to the reports.
- Restore the database with `scripts/demo_db.sh restore` before the presentation and after any rehearsal.

Presenter signatures: __DC and DA____________________  ______________________   Date: _12/06/2026____
