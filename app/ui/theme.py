"""Look of the desktop application: one style sheet in the colors of the project (deep teal and orange)."""

TEAL = "#0E4D5B"
TEAL_LIGHT = "#1B6B7C"
ORANGE = "#E8590C"
GREEN = "#2A9D8F"
RED = "#B23A48"
BACKGROUND = "#F4F8F9"
INK = "#1C2B33"

STYLE = f"""
QMainWindow, QWidget#page {{ background: {BACKGROUND}; }}
QWidget {{ color: {INK}; font-size: 13px; }}

QListWidget#nav {{ background: {TEAL}; border: none; padding: 10px 8px; outline: 0; }}
QListWidget#nav::item {{ color: #EAF3F4; padding: 11px 12px; border-radius: 7px; margin: 2px 0; }}
QListWidget#nav::item:hover:!selected {{ background: {TEAL_LIGHT}; }}
QListWidget#nav::item:selected {{ background: {ORANGE}; color: white; }}

QPushButton {{ background: {TEAL}; color: white; border: none; border-radius: 6px; padding: 7px 14px; font-weight: 600; }}
QPushButton:hover {{ background: #14677A; }}
QPushButton:pressed {{ background: #0A3944; }}
QPushButton:disabled {{ background: #A9BEC3; }}
QPushButton[secondary="true"] {{ background: white; color: {TEAL}; border: 1px solid {TEAL}; }}
QPushButton[secondary="true"]:hover {{ background: #E3F0F2; }}
QPushButton[primary="true"] {{ background: {ORANGE}; }}
QPushButton[primary="true"]:hover {{ background: #CF4C08; }}

QLineEdit, QSpinBox {{ background: white; border: 1px solid #B8C7CC; border-radius: 5px; padding: 5px 8px;
                       selection-background-color: {GREEN}; }}
QLineEdit:focus, QSpinBox:focus {{ border: 1px solid {ORANGE}; }}

QTableWidget {{ background: white; alternate-background-color: #F1F7F8; gridline-color: #E0E9EB; border: 1px solid #D3DEE1;
                selection-background-color: #CFE8E5; selection-color: {INK}; }}
QHeaderView::section {{ background: {TEAL}; color: white; padding: 6px 8px; border: none; font-weight: 600; }}
QTableCornerButton::section {{ background: {TEAL}; border: none; }}

QFrame#kpi {{ background: white; border: 1px solid #D3DEE1; border-radius: 10px; }}
QFrame#kpi[warning="true"] {{ background: #FFF4EA; border: 1px solid {ORANGE}; }}
QLabel#hint {{ background: #FFF4EA; color: #7A3E10; border: 1px solid #F4C9A3; border-radius: 6px; padding: 6px 10px; }}
QLabel#title {{ font-size: 22px; font-weight: 700; color: {TEAL}; }}
QLabel#section {{ font-weight: 700; color: {TEAL}; }}

QToolTip {{ background: {INK}; color: white; border: 1px solid {ORANGE}; border-radius: 4px; padding: 6px 8px; font-size: 13px; }}
QStatusBar {{ background: #EAF3F4; color: #33555E; }}
QMessageBox {{ background: white; }}
"""
