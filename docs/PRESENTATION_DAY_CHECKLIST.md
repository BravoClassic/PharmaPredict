# Presentation day checklist (December 8)

One page for both presenters. Full demo steps: `docs/DEMO_RUNBOOK.md`. Slides: `docs/report/PharmaPredict_Phase_III_Presentation.pptx`.
Daniel Cardona presents slides 1 to 12 (and 25, 26); Dare Akinpelu presents slides 13 to 23; both share 24, 27 and 28.

## The evening before

- [ ] Rehearsal done with a timer (`docs/REHEARSAL_REPORT.md` filled in). Target: 45 minutes, not more.
- [ ] Database back to the original data: `scripts/demo_db.sh restore`, then `scripts/demo_db.sh status` must show **93197** ledger rows and value **504943.6995**.
- [ ] A backup exists: `backups/pre-demo.sql` (if not, make it now with `scripts/demo_db.sh backup`, while the data are original).
- [ ] Both laptops: `git pull`, `python -m alembic current` shows `0009`, `python scripts/demo_smoke.py` ends with `SMOKE TEST: PASS`.
- [ ] The presentation exported to **PDF** as well, and a copy of the PPTX and the PDF on a USB stick (and in the cloud).
- [ ] The workbook, `backups/pre-demo.sql` and the repository bundle saved outside the laptop (USB or cloud). Never put `.env` in the cloud or share it.
- [ ] Chargers, a USB-C/HDMI adapter and a pointer or clicker packed.
- [ ] Reports and slides read once on screen in Word and PowerPoint (tables not cut, no empty slide).

## One hour before

- [ ] **Open Docker Desktop now** (it takes a few minutes) and wait until `docker ps` shows `pharmapredict-mysql` up.
- [ ] `scripts/demo_db.sh restore` again (the original data, even if you rehearsed this morning).
- [ ] `python scripts/demo_smoke.py` ends with `SMOKE TEST: PASS`.
- [ ] Notifications off (Do Not Disturb), other apps closed, battery charged and plugged in, screen never sleeps, brightness high.
- [ ] Start the application once to see that it opens, look at the Dashboard (**$504,944**, 3 below reorder point), then close it. Do not post anything yet.

## Ten minutes before, in the room

- [ ] Connect to the projector and check the resolution: the application window is 1200 x 780.
- [ ] Open the slides in presentation mode (first slide). Open the speaker notes on the laptop screen if you use them.
- [ ] Terminal ready in the project folder with the environment active (`source .venv/bin/activate`), font large.
- [ ] Application already open on the Dashboard, behind the slides, so the demo does not wait for it to start.
- [ ] Decide who advances the slides and who drives the application.

## During the presentation

| Minutes | Who | Part |
|---|---|---|
| 0 to 3 | Daniel | Problem and goals (slides 1 to 5) |
| 3 to 9 | Daniel | Data model and the ledger idea (slides 6 to 8) |
| 9 to 17 | Daniel | Rules inside the database, live (slides 9 to 12) |
| 17 to 32 | Dare | The application, live: dashboard, inventory, medications, dispense, adjustment, purchase order and receipt, orders and expiry (slides 13 to 21) |
| 32 to 37 | Dare | Reports and alerts, people stay in control (slides 22, 23) |
| 37 to 41 | Both | Tests, performance, backup and recovery (slides 24 to 26) |
| 41 to 45 | Both | Limits, next steps, questions (slides 27, 28) |

- Say the key message of each part first, then show it.
- Dispense **MED008**, quantity 1, any prescription number. Say that the application asks for confirmation.
- Do not fix a bug live for more than a minute: use the fallback below and move on.

## If something fails

| Problem | What to do (in less than a minute) |
|---|---|
| The application window does not open | Look in the Dock for the Python icon. If it still does not open, use the command line: `python -m app stock --pharmacy LOC001` and `python -m app fefo MED008 --pharmacy LOC001`. |
| "Database unavailable" or connection refused | `docker ps`. If the container is stopped: `docker start pharmapredict-mysql`, wait 10 seconds and press Refresh. If Docker itself is not running: `open -a Docker` and wait. |
| The numbers look different (value not $504,944, or the ledger bigger) | Someone rehearsed after the last restore. Say nothing; carry on: it is only a different value. Restore afterwards if you need the original data. |
| A refusal message you did not expect | Read it aloud: it is the database protecting the data, which is the point of the project. |
| The slides do not open | Open the PDF copy, or the USB stick copy. |
| The demo takes too long | Skip purchase order and receipt (slide 19) and go to the reports. |
| Total failure of the application | Show the views directly in MySQL: `SELECT * FROM vw_inventory_summary LIMIT 10;` and `SELECT * FROM vw_reorder_suggestion WHERE BelowReorderPoint = 1;`. The database is the main deliverable. |

## After the presentation

- [ ] `scripts/demo_db.sh restore` if the data are going to be used again.
- [ ] Note the questions asked and the feedback (for the final report).
- [ ] Phase II section E: percentages, comments and signatures; sign `docs/ACCEPTANCE_LOG.md` and `docs/RELEASE_ACCEPTANCE_CHECKLIST.md`.
- [ ] Merge pull request #57 once it is reviewed, and ask the repository owner for admin rights for both of you.
