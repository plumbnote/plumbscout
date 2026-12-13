"""First-run experience: the demo comparison, the demo workspace, the AI label and the first-run Guide."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from plumbscout.config import PlumbScoutConfig  # noqa: E402
from plumbscout.gui import create_application  # noqa: E402
from plumbscout.providers import NO_AI_LABEL, sync_provider_summary  # noqa: E402
from plumbscout.ui.main_window import PlumbScoutMainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return create_application(["plumbscout-test"])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(PlumbScoutMainWindow, "demo_dir", staticmethod(lambda: tmp_path / "demo"))
    own = PlumbScoutConfig.from_dict({
        "history_dir": str(tmp_path / "my-history"), "cache_dir": str(tmp_path / "cache"),
        "alerts": {"max_price_increase_pct": 50},
    })
    win = PlumbScoutMainWindow(config=own, settings=QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat),
                               providers_path=tmp_path / "providers.json", settings_path=tmp_path / "settings.json")
    yield win
    win.close()


def history_dir(win: PlumbScoutMainWindow) -> str:
    return win.scanner_panel.get_retrieval_and_snapshot_settings()["history_dir"]


def test_demo_comparison_shows_changes_removals_and_alerts(window, tmp_path):
    result = window.run_demo_comparison()
    counts = result["diff"]["counts"]
    assert counts["changed"] >= 3 and counts["removed"] == 1 and counts["added"] == 1
    assert window.tabs.currentIndex() == window.TAB_DIFF
    assert window.diff_panel.content.isVisibleTo(window) and not window.diff_panel.empty_state.isVisibleTo(window)
    alerts = window.diff_panel.current_alerts()
    assert any("FLUX-250" in a.message for a in alerts)  # the removed product trips an alert rule
    assert any("VALVE-15" in a.message for a in alerts)  # so does the price rise
    assert history_dir(window).startswith(str(tmp_path / "demo"))
    assert window.is_demo_active() and window.demo_banner.isVisibleTo(window)
    assert "Demo comparison" in window._status_label.text()


def test_demo_comparison_is_repeatable(window):
    first = window.run_demo_comparison()["diff"]["counts"]
    assert window.run_demo_comparison()["diff"]["counts"] == first  # not "no changes" the second time


def test_leaving_the_demo_restores_the_users_history_and_rules(window, tmp_path):
    window.load_demo_example()
    window.run_demo_comparison()  # entering twice must still remember the user's own setup
    assert window.leave_demo()
    assert history_dir(window) == str(tmp_path / "my-history")
    assert window.diff_panel.get_alert_rules().max_price_increase_pct == 50
    assert not window.is_demo_active() and not window.demo_banner.isVisibleTo(window)
    assert not window.diff_panel.content.isVisibleTo(window)
    assert not window.leave_demo()  # nothing to leave


def test_loading_a_config_ends_the_demo_with_that_configs_history(window, tmp_path):
    window.load_demo_example()
    cfg = tmp_path / "supplier.json"
    cfg.write_text('{"history_dir": "%s"}' % (tmp_path / "supplier-history").as_posix(), encoding="utf-8")
    window.load_config_file(cfg)
    assert not window.is_demo_active() and not window.demo_banner.isVisibleTo(window)
    assert history_dir(window).replace("\\", "/") == (tmp_path / "supplier-history").as_posix()


def test_diff_empty_state_offers_the_demo_comparison(window):
    window.diff_panel.empty_state.action_clicked.emit()
    assert window.diff_panel.current_alerts()


def test_status_bar_says_ai_is_not_needed_without_a_provider(window, tmp_path):
    assert window._provider_label.text() == NO_AI_LABEL == "AI: not needed"
    assert sync_provider_summary(tmp_path / "missing.json")["label"] == NO_AI_LABEL


def test_guide_opens_once_on_first_run(window):
    assert window.open_guide_on_first_run()
    QApplication.processEvents()
    assert window._guide.isVisible()
    window._guide.close()
    assert not window.open_guide_on_first_run()
