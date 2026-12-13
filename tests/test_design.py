"""The Plumbnote design system in PlumbScout: theme, accent, navigation, empty/error/loading states."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from plumbnote_common import design  # noqa: E402
from plumbscout.config import PlumbScoutConfig  # noqa: E402
from plumbscout.gui import create_application  # noqa: E402
from plumbscout.ui import theme  # noqa: E402
from plumbscout.ui.main_window import PlumbScoutMainWindow  # noqa: E402

UI = Path(__file__).resolve().parents[1] / "plumbscout" / "ui"


@pytest.fixture(scope="module")
def qapp():
    return create_application(["plumbscout-test"])


@pytest.fixture
def window(qapp, tmp_path):
    cfg = PlumbScoutConfig.from_dict({"history_dir": str(tmp_path / "history"), "cache_dir": str(tmp_path / "cache")})
    win = PlumbScoutMainWindow(config=cfg, settings=QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat),
                               providers_path=tmp_path / "providers.json", settings_path=tmp_path / "settings.json")
    win.apply_theme_mode("dark")
    yield win
    win.close()


@pytest.mark.parametrize("mode", ["dark", "light"])
def test_stylesheet_names_one_font_family(mode):
    # A fallback list ("Inter", "Segoe UI", ...) makes Qt scan every installed font at startup.
    families = re.findall(r"font-family:\s*([^;]+);", theme.build_stylesheet(mode))
    assert families and all("," not in f for f in families), families


def test_accent_is_the_catalogue_pink_and_readable():
    for mode, surfaces in (("dark", ("bg_surface", "bg_window")), ("light", ("bg_surface", "bg_window", "bg_surface_alt"))):
        t = theme.get_tokens(mode)
        assert t.accent == theme.ACCENTS[mode]
        for surface in surfaces:
            assert design.contrast(t.accent, getattr(t, surface)) >= 4.5, (mode, surface)
        assert design.contrast(t.text_on_accent, t.accent) >= 4.5, mode


def test_apply_theme_returns_resolved_name_and_status_colours_follow_it(qapp):
    assert theme.apply_theme(qapp, "light") == "light"
    assert theme.status_color("removed") == theme.get_tokens("light").danger
    assert theme.apply_theme(qapp, "neon") == "dark"
    assert theme.status_color("Added") == theme.get_tokens("dark").success
    assert theme.status_color("other") is None


def test_ui_code_writes_no_inline_stylesheets():
    offenders = [p.name for p in UI.glob("*.py") if p.name != "theme.py" and "setStyleSheet(" in p.read_text(encoding="utf-8")]
    assert offenders == []


def test_sidebar_switches_pages_and_marks_the_current_one(window):
    assert [b.text() for b in window.nav_buttons] == [p[0] for p in window.PAGES]
    window.nav_buttons[window.TAB_HISTORY].click()
    assert window.tabs.currentIndex() == window.TAB_HISTORY
    assert window.page_title.text() == "History"
    assert [b.property("active") for b in window.nav_buttons] == [False, False, False, True]
    assert window.tabs.tabBar().isHidden()


def test_theme_button_toggles_and_relabels(window):
    assert window.btn_theme.text() == "Light theme"
    window.btn_theme.click()
    assert window._current_theme == "light" and window.btn_theme.text() == "Dark theme"
    window.btn_theme.click()
    assert window._current_theme == "dark"


def test_diff_and_history_show_empty_states_until_there_is_data(window):
    window.show()
    window.tabs.setCurrentIndex(window.TAB_DIFF)
    QApplication.processEvents()
    assert window.diff_panel.empty_state.isVisible() and not window.diff_panel.content.isVisible()
    window.diff_panel.set_diff_result({"counts": {"added": 1, "changed": 0, "removed": 0},
                                       "rows": [{"status": "added", "unique_key": "A-1", "current": {"price": "1.00"}}]})
    assert not window.diff_panel.empty_state.isVisible() and window.diff_panel.content.isVisible()
    window.tabs.setCurrentIndex(window.TAB_HISTORY)
    QApplication.processEvents()
    assert window.history_panel.empty_state.isVisible() and not window.history_panel.main_splitter.isVisible()
    assert not window.history_panel.btn_compare.isEnabled()


def test_alert_line_uses_tones_not_inline_colours(window):
    panel = window.diff_panel
    panel.set_diff_result({"counts": {"added": 0, "changed": 0, "removed": 3},
                           "rows": [{"status": "removed", "unique_key": f"R-{i}", "previous": {"price": "1"}} for i in range(3)]})
    assert panel.alert_banner.property("tone") in ("warning", "danger")
    panel.chk_alerts_enabled.setChecked(False)
    assert panel.alert_banner.property("tone") == ""


def test_failed_scan_shows_an_error_banner_with_retry(window, tmp_path):
    window.show()
    window.tabs.setCurrentIndex(window.TAB_SCANNER)
    panel = window.scanner_panel
    panel.set_source(str(tmp_path / "missing.html"))
    panel.trigger_scan(save=True, wait=True)
    QApplication.processEvents()
    assert panel.error_banner.isVisible() and "Scan failed" in panel.error_banner.label.text()
    assert panel.error_banner.action.text() == "Retry"
    assert not panel.spinner.is_spinning()
    page = tmp_path / "page.html"
    page.write_text("<table><tr><td>A</td><td>1.00</td></tr></table>", encoding="utf-8")
    panel.set_source(str(page))
    panel._set_scanning_state(True)  # what a new scan does first
    assert not panel.error_banner.isVisible() and panel.spinner.is_spinning()
    panel._set_scanning_state(False)


def test_guide_matches_the_design_system(window):
    guide = window.open_guide()
    assert guide.next_button.property("variant") == "primary"
    assert guide.title_label.property("role") == "pageTitle"
    guide.start_tour(3)
    assert guide.tour_list.currentRow() == 3 and window.tabs.currentIndex() == window.TAB_DIFF
    assert guide.command_label.text().startswith("$ ") == guide.command_box.isVisibleTo(guide)
    guide.close()


def test_primary_actions_use_the_accent_variant(window):
    primaries = [b.text() for b in window.findChildren(QPushButton) if b.property("variant") == "primary"]
    assert {"Run scan", "Scan && save snapshot", "Run extraction preview", "Compare selected"} <= set(primaries)


def test_brand_mark_is_drawn(qapp):
    pm = theme.brand_pixmap(28)
    assert not pm.isNull() and pm.deviceIndependentSize().width() == 28
