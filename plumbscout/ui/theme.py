"""Qt 6 Fusion stylesheet for PlumbScout desktop."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

ACCENT_GOLD = "#DBCF77"
COLOR_ADDED = "#16A34A"
COLOR_CHANGED = "#D97706"
COLOR_REMOVED = "#DC2626"

_PLUMBSCOUT_QSS = f"""
QWidget {{
    font-size: 13px;
}}
QMainWindow, QDialog {{
    background-color: #1e1e1e;
    color: #e8e8e8;
}}
QTabWidget::pane {{
    border: 1px solid #3a3a3a;
    background: #252525;
    border-radius: 4px;
}}
QTabBar::tab {{
    background: #2d2d2d;
    color: #c8c8c8;
    padding: 8px 14px;
    margin-right: 2px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
}}
QTabBar::tab:selected {{
    background: #353535;
    color: {ACCENT_GOLD};
    border-bottom: 2px solid {ACCENT_GOLD};
}}
QToolBar {{
    background: #2a2a2a;
    border-bottom: 1px solid #3a3a3a;
    spacing: 6px;
    padding: 4px;
}}
QPushButton {{
    background-color: #3a3a3a;
    color: #f0f0f0;
    border: 1px solid #4a4a4a;
    border-radius: 4px;
    padding: 6px 12px;
    min-height: 1.2em;
}}
QPushButton:hover {{
    background-color: #454545;
    border-color: {ACCENT_GOLD};
}}
QPushButton:pressed {{
    background-color: #2f2f2f;
}}
QPushButton:disabled {{
    color: #666666;
    border-color: #333333;
}}
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background-color: #2a2a2a;
    color: #f0f0f0;
    border: 1px solid #4a4a4a;
    border-radius: 3px;
    padding: 4px 6px;
    selection-background-color: {ACCENT_GOLD};
    selection-color: #1a1a1a;
}}
QPlainTextEdit {{
    font-family: Consolas, "Courier New", monospace;
}}
QTableWidget {{
    background-color: #222222;
    alternate-background-color: #2a2a2a;
    gridline-color: #3a3a3a;
    color: #e8e8e8;
    border: 1px solid #3a3a3a;
}}
QTableWidget::item:selected {{
    background-color: #4a4428;
    color: #ffffff;
}}
QHeaderView::section {{
    background-color: #333333;
    color: {ACCENT_GOLD};
    padding: 6px;
    border: none;
    border-right: 1px solid #3a3a3a;
    border-bottom: 1px solid #3a3a3a;
    font-weight: bold;
}}
QListWidget {{
    background-color: #2a2a2a;
    border: 1px solid #4a4a4a;
    color: #e8e8e8;
}}
QListWidget::item:selected {{
    background-color: #4a4428;
}}
QCheckBox {{
    spacing: 6px;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid #5a5a5a;
    border-radius: 3px;
    background: #2a2a2a;
}}
QCheckBox::indicator:checked {{
    background: {ACCENT_GOLD};
    border-color: {ACCENT_GOLD};
}}
QStatusBar {{
    background: #2a2a2a;
    color: #b0b0b0;
    border-top: 1px solid #3a3a3a;
}}
QMenuBar {{
    background: #2a2a2a;
    color: #e0e0e0;
}}
QMenuBar::item:selected {{
    background: #3a3a3a;
}}
QMenu {{
    background: #2d2d2d;
    color: #e8e8e8;
    border: 1px solid #4a4a4a;
}}
QMenu::item:selected {{
    background: #4a4428;
}}
QLabel#kpiAdded {{
    color: {COLOR_ADDED};
    font-weight: bold;
}}
QLabel#kpiChanged {{
    color: {COLOR_CHANGED};
    font-weight: bold;
}}
QLabel#kpiRemoved {{
    color: {COLOR_REMOVED};
    font-weight: bold;
}}
QLabel#kpiTotal {{
    color: {ACCENT_GOLD};
    font-weight: bold;
}}
"""


def apply_theme(app: QApplication) -> None:
    """Apply clean Qt6 Fusion styling with PlumbScout brand accents."""
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#1e1e1e"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#e8e8e8"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#2a2a2a"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#252525"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#f0f0f0"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#3a3a3a"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#f0f0f0"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT_GOLD))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#1a1a1a"))
    app.setPalette(palette)
    app.setStyleSheet(_PLUMBSCOUT_QSS)