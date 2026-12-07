"""Capture screenshots of the desktop application screens (Phase III evidence).

Usage:
    python scripts/capture_ui_screenshots.py                 # writes PNG files to docs/img/ui
    python scripts/capture_ui_screenshots.py --out FOLDER

The application runs without a visible window (Qt "offscreen" platform) against the database of .env.
It only reads: no button that writes data is pressed, so the database is not changed.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.db import make_session_factory  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "docs" / "img" / "ui")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    app = QApplication(sys.argv)
    window = MainWindow(make_session_factory())
    window.resize(1200, 780)
    window.show()
    shots = []

    def snap(name: str) -> None:
        app.processEvents()
        path = args.out / f"{name}.png"
        window.grab().save(str(path))
        shots.append(path.name)

    window.nav.setCurrentRow(0)
    window.dashboard.refresh()
    snap("00-dashboard")

    window.nav.setCurrentRow(1)
    window.inventory.refresh()
    snap("01-inventory")

    window.nav.setCurrentRow(2)
    window.catalog.search.setText("")
    window.catalog.load_medications()
    window.catalog.medications.selectRow(0)
    snap("09-medications-and-lots")

    window.nav.setCurrentRow(3)
    window.dispense.medication.setText("MED008")
    window.dispense.rx.setText("RX-DEMO-0001")
    window.dispense.quantity.setValue(25)
    window.dispense.load_fefo()
    snap("02-dispense-fefo")

    window.nav.setCurrentRow(4)
    window.adjust.batch.setText("BAT00471")
    snap("03-adjustment")

    window.nav.setCurrentRow(5)
    snap("04-purchasing-receiving")

    window.nav.setCurrentRow(6)
    window.orders.refresh()
    window.orders.orders.selectRow(0)
    snap("10-orders")

    window.nav.setCurrentRow(7)
    window.expiry.refresh()
    snap("11-expiry")

    window.nav.setCurrentRow(2)
    window.catalog.medications.selectRow(0)
    window.catalog.tabs.setCurrentIndex(1)
    window.catalog.lots.selectRow(0)
    snap("12-lot-ledger")

    window.nav.setCurrentRow(8)
    for name, action in (("05-report-low-stock", window.reports.low_stock), ("06-report-expiring", window.reports.expiring),
                         ("07-report-valuation", window.reports.valuation), ("08-report-history", window.reports.history)):
        action()
        snap(name)

    print(f"Wrote {len(shots)} screenshots to {args.out}: " + ", ".join(shots))
    return 0


if __name__ == "__main__":
    sys.exit(main())
