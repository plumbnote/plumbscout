"""PlumbScout's theme: the shared Plumbnote design system with PlumbScout's accent.

Tokens, stylesheet, fonts and icons live in ``plumbnote_common`` so every Plumb app looks the
same. This module binds them to PlumbScout (app id, accent), adds the few rules only PlumbScout
needs (status bar, menu bar, diff KPIs and alert line) and keeps the names the GUI already uses.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from plumbnote_common import design
from plumbnote_common import qt as pn
from plumbnote_common.design import TYPE, Palette

APP_ID = "plumbscout"
THEMES = design.THEMES  # "dark", "light", "system"

# The pink of PlumbScout's tile in PlumbCenter's catalogue (#db2777 / #f9a8d4), so the app and
# its tile match. #db2777 itself is 4.3:1 on the light window colour, so light uses the deeper
# #be185d (5.6:1). Founder's call: to go back to the 1.x gold, return None here and the shared
# APP_ACCENTS value (#dbcf77 / #6f6214) is used.
ACCENTS = {"dark": "#f9a8d4", "light": "#be185d"}

# PlumbScout's tile in PlumbCenter's catalogue: the same mark in the app's sidebar.
TILE_COLOR = "#db2777"

_applied: Optional[tuple] = None  # (theme, accent) last applied, so a repeat is free
_current: Palette = design.palette("dark", APP_ID, accent=ACCENTS["dark"])


def resolve_theme_mode(app: Optional[QApplication], mode: str) -> str:
    """Resolve 'dark', 'light' or 'system' to 'dark' or 'light'; anything unknown is dark."""
    normalized = str(mode or "dark").strip().lower()
    if normalized not in THEMES:
        return "dark"
    return pn.resolve_theme(normalized)


def get_tokens(mode: str = "dark") -> Palette:
    """The palette for a theme ("system" follows the OS)."""
    resolved = resolve_theme_mode(QApplication.instance(), mode)
    return design.palette(resolved, APP_ID, accent=ACCENTS.get(resolved))


def current_tokens() -> Palette:
    """The palette applied last (dark until a theme is applied)."""
    return _current


def _extra_qss(t: Palette) -> str:
    """Rules for widgets the shared stylesheet leaves to the app. No font-family here: one
    family is named by the shared sheet, and a fallback list costs ~0.8 s at startup."""
    return f"""
QMenuBar {{ background-color: {t.bg_window}; color: {t.text_secondary}; border-bottom: 1px solid {t.border_subtle}; }}
QMenuBar::item {{ background: transparent; padding: 4px 10px; border-radius: 4px; }}
QMenuBar::item:selected {{ background-color: {t.bg_surface_hover}; color: {t.text_primary}; }}
QStatusBar {{ background-color: {t.bg_sidebar}; border-top: 1px solid {t.border_subtle}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ font-size: {TYPE["caption"]}px; color: {t.text_muted}; padding: 2px 8px; }}
QTabWidget::pane {{ border: none; background: transparent; }}
QFrame#pageHeader {{ background-color: {t.bg_window}; border-bottom: 1px solid {t.border_subtle}; }}
QDoubleSpinBox {{ background-color: {t.bg_input}; color: {t.text_primary}; border: 1px solid {t.border_default};
    border-radius: 6px; padding: 4px 8px; }}
QDoubleSpinBox:focus {{ border-color: {t.accent}; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0px; border: none; }}
QLabel[kpi="true"] {{ font-size: {TYPE["subhead"]}px; font-weight: 600; color: {t.text_primary}; }}
QLabel[kpiTone="success"] {{ color: {t.success}; }}
QLabel[kpiTone="warning"] {{ color: {t.warning}; }}
QLabel[kpiTone="danger"] {{ color: {t.danger}; }}
QLabel#alertBanner {{ border-radius: 6px; padding: 8px 12px; background-color: {t.neutral_soft}; color: {t.text_secondary}; }}
QLabel#alertBanner[tone="success"] {{ background-color: {t.success_soft}; color: {t.success}; }}
QLabel#alertBanner[tone="warning"] {{ background-color: {t.warning_soft}; color: {t.warning}; }}
QLabel#alertBanner[tone="danger"] {{ background-color: {t.danger_soft}; color: {t.danger}; }}
QDialog#guideDialog QListWidget {{ background-color: {t.bg_sidebar}; border: 1px solid {t.border_subtle}; border-radius: 8px; padding: 4px; }}
QDialog#guideDialog QListWidget::item {{ padding: 6px 8px; border: none; border-radius: 6px; color: {t.text_secondary}; }}
QDialog#guideDialog QListWidget::item:selected {{ background-color: {t.accent_soft}; color: {t.text_primary}; }}
"""


def build_stylesheet(mode: str = "dark") -> str:
    """The application QSS for a theme."""
    t = get_tokens(mode)
    return pn.build_stylesheet(t) + _extra_qss(t)


def apply_theme(app: QApplication, mode: str = "dark") -> str:
    """Load the bundled fonts and style the whole application; returns 'dark' or 'light'.

    Call it before building widgets. Applying the same theme again does nothing, so the second
    call at startup (from the settings watcher) does not restyle every widget.
    """
    global _applied, _current
    t = get_tokens(mode)
    if _applied == (t.name, t.accent) and app.styleSheet():
        return t.name
    pn.load_fonts()
    app.setStyle("Fusion")
    app.setPalette(pn._qpalette(t))  # the same QPalette pn.apply_theme sets; it takes no accent override
    app.setStyleSheet(pn.build_stylesheet(t) + _extra_qss(t))
    _applied, _current = (t.name, t.accent), t
    return t.name


def status_color(status: str) -> "str | None":
    """Readable colour for an added/changed/removed status in the active theme (WCAG AA)."""
    t = _current
    return {"added": t.success, "changed": t.warning, "removed": t.danger}.get(str(status).lower())


def section_label(text: str, parent: Optional[QWidget] = None) -> QLabel:
    """A section heading in the shared type scale."""
    label = QLabel(text, parent)
    label.setProperty("role", "sectionTitle")
    return label


def brand_pixmap(size: int = 28) -> QPixmap:
    """PlumbScout's mark: the pink "Sc" tile PlumbCenter's catalogue shows for it."""
    dpr = 2.0
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(dpr)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(TILE_COLOR))
    rect = QRectF(0, 0, size, size)
    painter.drawRoundedRect(rect, size * 0.24, size * 0.24)
    font = QFont(design.FONT_UI)
    font.setPixelSize(max(8, round(size * 0.42)))
    font.setWeight(QFont.Weight.DemiBold)
    painter.setFont(font)
    painter.setPen(QColor("#ffffff"))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Sc")
    painter.end()
    return pm


def icon(name: str, active: bool = False):
    """A Lucide icon tinted for the active theme: muted, or the accent when ``active``."""
    t = _current
    return pn.icon(name, t.accent if active else t.text_muted)
