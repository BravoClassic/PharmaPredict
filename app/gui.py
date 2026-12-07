"""Desktop application entry point."""
from __future__ import annotations

import sys
from PySide6.QtWidgets import QApplication

from .db import make_session_factory
from .ui.main_window import MainWindow


def main() -> int:
    app=QApplication(sys.argv)
    app.setApplicationName("PharmaPredict")
    window=MainWindow(make_session_factory())
    window.show()
    return app.exec()


if __name__=="__main__":
    raise SystemExit(main())
