"""Scheduler tests: interval parsing, watch loop, reports, webhooks, CLI watch/templates, GUI auto-scan."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from plumbscout.alerts import AlertRules
from plumbscout.config import PlumbScoutConfig
from plumbscout.scheduler import (
    build_webhook_payload,
    parse_interval,
    render_report,
    run_watch,
    scan_once,
    validate_webhook_url,
)

ROOT = Path(__file__).resolve().parents[1]
HTML_V1 = "<table><tr><td>P-14</td><td>24.00</td></tr><tr><td>P-20</td><td>32.50</td></tr></table>"
HTML_V2 = "<table><tr><td>P-14</td><td>30.00</td></tr></table>"  # +25% and P-20 removed


def _config(tmp_path: Path) -> PlumbScoutConfig:
    return PlumbScoutConfig.from_dict({
        "schema": {"sku": "str", "price": "decimal"},
        "required_fields": ["sku", "price"],
        "price_fields": ["price"],
        "unique_key_fields": ["sku"],
        "column_indexes": {"sku": 0, "price": 1},
        "allowlist": [],
        "pacing_delay": 0,
        "cache_dir": str(tmp_path / "cache"),
        "history_dir": str(tmp_path / "history"),
    })


@pytest.mark.parametrize(
    "text,expected",
    [("90", 90.0), ("30s", 30.0), ("15m", 900.0), ("6h", 21600.0), ("1d", 86400.0), (" 2 H ", 7200.0)],
)
def test_parse_interval_units(text, expected):
    assert parse_interval(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "5x", "-1m", "3s"])
def test_parse_interval_rejects_bad_or_too_short(text):
    with pytest.raises(ValueError):
        parse_interval(text)


def test_validate_webhook_url_requires_https_except_localhost():
    assert validate_webhook_url("https://hooks.example.com/x") == "https://hooks.example.com/x"
    assert validate_webhook_url("http://localhost:8080/hook") == "http://localhost:8080/hook"
    assert validate_webhook_url("http://127.0.0.1/hook")
    for bad in ("http://example.com/hook", "ftp://x", "file:///etc/passwd", "", "http://localhost.evil.com/"):
        with pytest.raises(ValueError):
            validate_webhook_url(bad)


def test_render_report_formats_and_rejects_unknown():
    diff = {"rows": [], "counts": {"added": 0, "changed": 0, "removed": 0, "unchanged": 0, "total": 0}}
    assert json.loads(render_report(diff, "json"))["counts"]["added"] == 0
    assert "status" in render_report(diff, "csv")
    assert "PlumbScout" in render_report(diff, ".md")
    assert "<html" in render_report(diff, "html")
    with pytest.raises(ValueError):
        render_report(diff, "xlsx")


def test_run_watch_detects_change_between_runs_and_stops_on_alert(tmp_path: Path):
    source = tmp_path / "catalogue.html"
    source.write_text(HTML_V1, encoding="utf-8")
    cfg = _config(tmp_path)
    sleeps = []

    def fake_sleep(seconds):
        sleeps.append(seconds)
        source.write_text(HTML_V2, encoding="utf-8")  # supplier edits the page between scans

    runs = run_watch(
        str(source),
        cfg,
        AlertRules(max_price_increase_pct=10.0, max_removed_count=1),
        interval=60,
        max_runs=5,
        stop_on_alert=True,
        sleep=fake_sleep,
        report_path=tmp_path / "report.md",
    )
    assert [r.ok for r in runs] == [True, True]
    assert sleeps == [60]
    assert runs[0].alerts == []
    assert {a.rule for a in runs[1].alerts} == {"max_price_increase_pct", "max_removed_count"}
    assert runs[1].diff["counts"]["removed"] == 1
    assert "P-14" in (tmp_path / "report.md").read_text(encoding="utf-8")


def test_scan_once_failure_is_reported_not_raised(tmp_path: Path):
    outcome = scan_once(str(tmp_path / "missing.html"), _config(tmp_path), AlertRules())
    assert outcome.ok is False
    assert "not found" in (outcome.error or "")


def test_run_watch_rejects_zero_runs(tmp_path: Path):
    with pytest.raises(ValueError):
        run_watch("x", _config(tmp_path), AlertRules(), interval=60, max_runs=0)


class _Capture(BaseHTTPRequestHandler):
    received: list = []

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", 0))
        _Capture.received.append(json.loads(self.rfile.read(length)))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_args):
        pass


def test_webhook_posts_payload_only_when_alerts_fire(tmp_path: Path):
    _Capture.received = []
    server = HTTPServer(("127.0.0.1", 0), _Capture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/hook"
    try:
        source = tmp_path / "c.html"
        source.write_text(HTML_V1, encoding="utf-8")
        cfg = _config(tmp_path)
        rules = AlertRules(max_price_increase_pct=10.0)
        first = scan_once(str(source), cfg, rules, webhook_url=url)
        assert first.notified is False
        source.write_text(HTML_V2, encoding="utf-8")
        second = scan_once(str(source), cfg, rules, webhook_url=url)
        assert second.notified is True
    finally:
        server.shutdown()
        server.server_close()
    assert len(_Capture.received) == 1
    payload = _Capture.received[0]
    assert payload["counts"]["changed"] == 1
    assert {a["rule"] for a in payload["alerts"]} == {"max_price_increase_pct", "max_removed_count"}
    assert payload["text"] == payload["content"]


def test_build_webhook_payload_truncates_alert_list():
    from plumbscout.alerts import AlertViolation

    alerts = [AlertViolation("warning", "r", f"msg {i}") for i in range(5)]
    payload = build_webhook_payload("src", {"counts": {"changed": 5}}, alerts)
    assert "(+2 more)" in payload["text"]
    assert len(payload["alerts"]) == 5


def _cli(*args, cwd: Path):
    return subprocess.run(
        [sys.executable, "-m", "plumbscout", *args],
        capture_output=True,
        text=True,
        cwd=str(cwd),
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        timeout=60,
    )


def test_cli_version_and_templates(tmp_path: Path):
    from plumbscout import __version__

    assert _cli("--version", cwd=tmp_path).stdout.strip() == f"plumbscout {__version__}"
    listing = _cli("templates", cwd=tmp_path)
    assert listing.returncode == 0 and "multi_currency" in listing.stdout
    cfg = json.loads(_cli("templates", "multi_currency", cwd=tmp_path).stdout)
    assert cfg["unique_key_fields"] == ["currency", "sku"]
    PlumbScoutConfig.from_dict(cfg)  # template config is loadable
    assert _cli("templates", "nope", cwd=tmp_path).returncode == 2


def test_cli_scan_fail_on_alert_and_report(tmp_path: Path):
    source = tmp_path / "c.html"
    source.write_text(HTML_V1, encoding="utf-8")
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps({
        "schema": {"sku": "str", "price": "decimal"},
        "required_fields": ["sku", "price"],
        "price_fields": ["price"],
        "unique_key_fields": ["sku"],
        "column_indexes": {"sku": 0, "price": 1},
        "history_dir": str(tmp_path / "h"),
        "alerts": {"max_price_increase_pct": 50, "max_removed_count": 0},
    }), encoding="utf-8")

    assert _cli("scan", str(source), "--config", str(cfg_path), "--fail-on-alert", cwd=tmp_path).returncode == 0
    source.write_text(HTML_V2, encoding="utf-8")
    # +25% is under the config's 50% rule and removals are disabled -> no alert
    quiet = _cli("scan", str(source), "--config", str(cfg_path), "--fail-on-alert", cwd=tmp_path)
    assert quiet.returncode == 0, quiet.stderr
    # CLI override tightens the rule -> alert -> exit 1, report written
    source.write_text(HTML_V1, encoding="utf-8")
    loud = _cli(
        "scan", str(source), "--config", str(cfg_path), "--max-drop", "10", "--max-added", "1",
        "--fail-on-alert", "--report", str(tmp_path / "out.html"), cwd=tmp_path,
    )
    assert loud.returncode == 1
    assert "ALERT" in loud.stderr
    assert "<html" in (tmp_path / "out.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16"])
def test_cli_scan_accepts_bom_config_from_powershell_redirect(tmp_path: Path, encoding: str):
    """`plumbscout templates X > scout.json` in Windows PowerShell writes a BOM."""
    source = tmp_path / "c.html"
    source.write_text(HTML_V1, encoding="utf-8")
    cfg_path = tmp_path / "scout.json"
    cfg_path.write_text(json.dumps({
        "schema": {"sku": "str", "price": "decimal"},
        "column_indexes": {"sku": 0, "price": 1},
        "unique_key_fields": ["sku"],
        "price_fields": ["price"],
        "history_dir": str(tmp_path / "h"),
        "alerts": {"max_removed_count": 1},
    }), encoding=encoding)

    first = _cli("scan", str(source), "--config", str(cfg_path), cwd=tmp_path)
    assert first.returncode == 0, first.stderr
    source.write_text(HTML_V2, encoding="utf-8")
    # The config's alerts block must be read too, not silently dropped.
    second = _cli("scan", str(source), "--config", str(cfg_path), "--fail-on-alert", cwd=tmp_path)
    assert second.returncode == 1, second.stderr
    assert "ALERT" in second.stderr


def test_cli_watch_single_run_and_bad_interval(tmp_path: Path):
    source = tmp_path / "c.html"
    source.write_text(HTML_V1, encoding="utf-8")
    ok = _cli("watch", str(source), "--every", "10s", "--max-runs", "1", cwd=tmp_path)
    assert ok.returncode == 0, ok.stderr
    assert "run 1:" in ok.stdout
    assert _cli("watch", str(source), "--every", "1s", cwd=tmp_path).returncode == 2
    assert _cli("watch", str(source), "--webhook", "http://example.com", "--max-runs", "1", cwd=tmp_path).returncode == 2


def test_history_refresh_shows_records_of_newest_snapshot(tmp_path: Path):
    """Regression: refreshing after a new scan must not keep the old snapshot's records."""
    from plumbscout.gui import create_application
    from plumbscout.snapshot import SnapshotHistory
    from plumbscout.ui.history_panel import HistoryPanelWidget

    app = create_application(["plumbscout-test"])
    cfg = _config(tmp_path)
    history = SnapshotHistory(cfg.snapshot)
    history.save_snapshot([{"unique_key": "P-1", "data": {"sku": "P-1", "price": "10"}}])
    panel = HistoryPanelWidget()
    try:
        panel.set_config(cfg)
        panel.refresh_history()
        assert panel.records_table.item(0, 1).text() == "10"

        import time

        time.sleep(1.1)  # created_at has one-second resolution
        history.save_snapshot([{"unique_key": "P-1", "data": {"sku": "P-1", "price": "12"}}])
        panel.refresh_history()
        assert panel.records_table.item(0, 1).text() == "12"
    finally:
        panel.deleteLater()
        app.processEvents()


def test_gui_auto_scan_timer_and_tray_notification(tmp_path: Path):
    from PySide6.QtCore import QSettings

    from plumbscout.gui import create_application
    from plumbscout.ui.main_window import PlumbScoutMainWindow

    app = create_application(["plumbscout-test"])
    settings = QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat)
    win = PlumbScoutMainWindow(
        settings=settings,
        providers_path=tmp_path / "providers.json",
        settings_path=tmp_path / "settings.json",
    )
    try:
        panel = win.scanner_panel
        panel.spin_auto_minutes.setValue(5)
        panel.set_auto_scan_enabled(True)
        assert panel.is_auto_scan_enabled()
        assert panel.chk_auto_scan.isChecked()
        assert panel.auto_scan_timer.interval() == 5 * 60 * 1000

        # Simulate a timer tick against a real file and confirm it is flagged as scheduled
        source = tmp_path / "c.html"
        source.write_text(HTML_V1, encoding="utf-8")
        panel.set_source(str(source))
        panel.history_edit.setText(str(tmp_path / "history"))
        panel.cache_edit.setText(str(tmp_path / "cache"))
        panel._on_auto_scan_tick()
        assert panel.last_scan_was_scheduled() is True
        panel.wait_for_active_scan()

        # A manual scan clears the scheduled flag
        panel.trigger_scan(save=False, wait=True)
        assert panel.last_scan_was_scheduled() is False

        from plumbscout.diff_service import compute_detailed_diff

        prev = [{"unique_key": "P-1", "data": {"sku": "P-1", "price": "10.00"}}]
        curr = [{"unique_key": "P-1", "data": {"sku": "P-1", "price": "20.00"}}]
        diff = compute_detailed_diff(curr, prev, price_fields=["price"])
        win.diff_panel.set_diff_result(diff)
        assert win.notify_scheduled_alerts(diff) == 1

        panel.set_auto_scan_enabled(False)
        assert not panel.is_auto_scan_enabled()
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()

    reopened = QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat)
    assert int(reopened.value("scheduler/minutes")) == 5
