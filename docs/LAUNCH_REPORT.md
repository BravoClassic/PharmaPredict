# Launch report (DEP-01)

Record of starting the application from the repository, run on the development machine on 2026-12-06.

| Step | Command | Result |
|---|---|---|
| Database running | `docker ps` | `pharmapredict-mysql` up, port 3307 |
| Schema version | `python -m alembic current` | `0009 (head)` |
| Dependencies | `pip install -r requirements.txt` (PySide6 6.12.1) | installed |
| Smoke test | `python scripts/demo_smoke.py` | 60 medications, 93,197 movements, valuation 504,943.70, `SMOKE TEST: PASS` |
| Application | `python -m app` (and a windowless run for screenshots, `scripts/capture_ui_screenshots.py`) | seven screens load with the real data; 10 screenshots in `docs/img/ui` |
| Fallback | `python -m app stock --pharmacy LOC001` | prints the inventory summary |
| Tests | `python -m pytest -q` | all pass (see `docs/ACCEPTANCE_LOG.md`) |

**Fix found during the launch.** `scripts/demo_smoke.py` failed with "No module named app" when started as the runbook says. It
now adds the repository folder to the import path.

**Not yet done.** A start from a fresh machine by a second person (DEP-01 criterion, DB-05 criterion). The steps for it are in
`docs/USER_GUIDE.md` and `docs/LOCAL_SETUP.md`.
