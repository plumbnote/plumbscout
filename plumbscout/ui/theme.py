"""Qt 6 Fusion stylesheets (dark & light) for PlumbScout desktop."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

ACCENT_GOLD = "#DBCF77"
ACCENT_GOLD_DARK = "#8A7B20"
COLOR_ADDED = "#16A34A"
COLOR_CHANGED = "#D97706"
COLOR_REMOVED = "#DC2626"
# Status text colours with at least 4.5:1 contrast (WCAG AA) on each theme's table backgrounds.
STATUS_COLORS = {
    "dark": {"added": "#4ADE80", "changed": "#FBBF24", "removed": "#F87171"},
    "light": {"added": "#15803D", "changed": "#B45309", "removed": "#B91C1C"},
}


def status_color(status: str) -> "str | None":
    """Readable colour for an added/changed/removed status in the active theme."""
    app = QApplication.instance()
    dark = app is None or app.palette().color(QPalette.ColorRole.Base).lightness() < 128
    return STATUS_COLORS["dark" if dark else "light"].get(status.lower())

_PLUMBSCOUT_DARK_QSS = f"""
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
    color: {STATUS_COLORS['dark']['added']};
    font-weight: bold;
}}
QLabel#kpiChanged {{
    color: {STATUS_COLORS['dark']['changed']};
    font-weight: bold;
}}
QLabel#kpiRemoved {{
    color: {STATUS_COLORS['dark']['removed']};
    font-weight: bold;
}}
QLabel#kpiTotal {{
    color: {ACCENT_GOLD};
    font-weight: bold;
}}
"""

_PLUMBSCOUT_LIGHT_QSS = f"""
QWidget {{
    font-size: 13px;
}}
QMainWindow, QDialog {{
    background-color: #f6f7f9;
    color: #1f242b;
}}
QTabWidget::pane {{
    border: 1px solid #d5dae0;
    background: #ffffff;
    border-radius: 4px;
}}
QTabBar::tab {{
    background: #e9edf2;
    color: #333a42;
    padding: 8px 14px;
    margin-right: 2px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
}}
QTabBar::tab:selected {{
    background: #ffffff;
    color: #1f242b;
    border-bottom: 2px solid {ACCENT_GOLD_DARK};
    font-weight: bold;
}}
QToolBar {{
    background: #ffffff;
    border-bottom: 1px solid #d5dae0;
    spacing: 6px;
    padding: 4px;
}}
QPushButton {{
    background-color: #ffffff;
    color: #1f242b;
    border: 1px solid #c5cbd3;
    border-radius: 4px;
    padding: 6px 12px;
    min-height: 1.2em;
}}
QPushButton:hover {{
    background-color: #f0f3f7;
    border-color: {ACCENT_GOLD_DARK};
}}
QPushButton:pressed {{
    background-color: #e4e8ee;
}}
QPushButton:disabled {{
    color: #9aa3ad;
    border-color: #dde2e7;
}}
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background-color: #ffffff;
    color: #1f242b;
    border: 1px solid #c5cbd3;
    border-radius: 3px;
    padding: 4px 6px;
    selection-background-color: {ACCENT_GOLD};
    selection-color: #1a1a1a;
}}
QPlainTextEdit {{
    font-family: Consolas, "Courier New", monospace;
}}
QTableWidget {{
    background-color: #ffffff;
    alternate-background-color: #f8f9fb;
    gridline-color: #e2e6ec;
    color: #1f242b;
    border: 1px solid #d5dae0;
}}
QTableWidget::item:selected {{
    background-color: #f2ecc4;
    color: #1a1a1a;
}}
QHeaderView::section {{
    background-color: #eef1f5;
    color: #1f242b;
    padding: 6px;
    border: none;
    border-right: 1px solid #d5dae0;
    border-bottom: 1px solid #d5dae0;
    font-weight: bold;
}}
QListWidget {{
    background-color: #ffffff;
    border: 1px solid #c5cbd3;
    color: #1f242b;
}}
QListWidget::item:selected {{
    background-color: #f2ecc4;
    color: #1a1a1a;
}}
QCheckBox {{
    spacing: 6px;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid #9aa3ad;
    border-radius: 3px;
    background: #ffffff;
}}
QCheckBox::indicator:checked {{
    background: {ACCENT_GOLD_DARK};
    border-color: {ACCENT_GOLD_DARK};
}}
QStatusBar {{
    background: #eef1f5;
    color: #3f4752;
    border-top: 1px solid #d5dae0;
}}
QMenuBar {{
    background: #ffffff;
    color: #1f242b;
}}
QMenuBar::item:selected {{
    background: #e9edf2;
}}
QMenu {{
    background: #ffffff;
    color: #1f242b;
    border: 1px solid #c5cbd3;
}}
QMenu::item:selected {{
    background: #f2ecc4;
}}
QLabel#kpiAdded {{
    color: {STATUS_COLORS['light']['added']};
    font-weight: bold;
}}
QLabel#kpiChanged {{
    color: {STATUS_COLORS['light']['changed']};
    font-weight: bold;
}}
QLabel#kpiRemoved {{
    color: {STATUS_COLORS['light']['removed']};
    font-weight: bold;
}}
QLabel#kpiTotal {{
    color: {ACCENT_GOLD_DARK};
    font-weight: bold;
}}
"""

# Backward-compatible alias
_PLUMBSCOUT_QSS = _PLUMBSCOUT_DARK_QSS


def resolve_theme_mode(app: QApplication, mode: str) -> str:
    """Resolve 'dark', 'light', or 'system' to a concrete 'dark' or 'light' mode."""
    normalized = (mode or "dark").strip().lower()
    if normalized in ("dark", "light"):
        return normalized
    if normalized == "system":
        try:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Light:
                return "light"
        except Exception:
            pass
    return "dark"


def apply_theme(app: QApplication, mode: str = "dark") -> str:
    """Apply clean Qt6 Fusion styling with PlumbScout brand accents.

    Returns the resolved concrete theme mode ('dark' or 'light').
    """
    resolved = resolve_theme_mode(app, mode)
    app.setStyle("Fusion")
    palette = QPalette()
    if resolved == "light":
        palette.setColor(QPalette.ColorRole.Window, QColor("#f6f7f9"))
        palette.setColor(QPalette.ColorRole.WindowText, QColor("#1f242b"))
        palette.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
        palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#f8f9fb"))
        palette.setColor(QPalette.ColorRole.Text, QColor("#1f242b"))
        palette.setColor(QPalette.ColorRole.Button, QColor("#ffffff"))
        palette.setColor(QPalette.ColorRole.ButtonText, QColor("#1f242b"))
        palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT_GOLD))
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#1a1a1a"))
        app.setPalette(palette)
        app.setStyleSheet(_PLUMBSCOUT_LIGHT_QSS)
    else:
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
        app.setStyleSheet(_PLUMBSCOUT_DARK_QSS)
    return resolved
