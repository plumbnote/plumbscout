"""Offscreen PySide6 Qt 6 GUI tests for PlumbScout 1.0.0 desktop application.

Run with: QT_QPA_PLATFORM=offscreen pytest tests/test_gui_offscreen.py -v
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from plumbscout.config import PlumbScoutConfig
from plumbscout.gui import create_application, create_main_window
from plumbscout.ui.main_window import PlumbScoutMainWindow


DEMO_HTML_V1 = (
    "<table>"
    "<tr><td>P-14</td><td>26.00</td></tr>"
    "<tr><td>P-20</td><td>32.50</td></tr>"
    "</table>"
)

DEMO_HTML_V2 = (
    "<table>"
    "<tr><td>P-14</td><td>24.00</td></tr>"
    "<tr><td>P-30</td><td>15.00</td></tr>"
    "</table>"
)


@pytest.fixture(scope="module")
def qapp():
    app = create_application(["plumbscout-test"])
    yield app


@pytest.fixture
def window(qapp, tmp_path):
    cfg = PlumbScoutConfig.from_dict(
        {
            "schema": {"sku": "str", "price": "decimal"},
            "required_fields": ["sku", "price"],
            "price_fields": ["price"],
            "unique_key_fields": ["sku"],
            "column_indexes": {},
            "allowlist": ["allowed.example.com"],
            "max_redirects": 3,
            "pacing_delay": 0.0,
            "cache_dir": str(tmp_path / "cache"),
            "history_dir": str(tmp_path / "history"),
            "export_formats": ["json", "csv"],
            "deterministic_reporting": True,
        }
    )
    win = create_main_window(config=cfg)
    yield win
    win.close()


def test_main_window_initializes_all_four_tabs(window: PlumbScoutMainWindow):
    assert window.tabs.count() == 4
    assert "PlumbScout" in window.windowTitle()
    assert window.schema_mapper is not None
    assert window.scanner_panel is not None
    assert window.diff_panel is not None
    assert window.history_panel is not None


def test_schema_mapper_inspect_extract_and_config_roundtrip(window: PlumbScoutMainWindow, tmp_path: Path):
    mapper = window.schema_mapper
    mapper.load_html_text(DEMO_HTML_V1)
    records = mapper.run_preview()
    assert len(records) == 2
    assert records[0]["unique_key"] == "P-14" or records[0].get("sku") == "P-14"

    # Save & reload config JSON
    cfg_file = tmp_path / "saved_config.json"
    mapper.save_config_to_file(str(cfg_file))
    assert cfg_file.exists()
    parsed = json.loads(cfg_file.read_text(encoding="utf-8"))
    assert parsed["schema"] == {"sku": "str", "price": "decimal"}

    mapper.load_config_from_file(str(cfg_file))
    reloaded = mapper.get_config()
    assert reloaded.extraction.schema == {"sku": "str", "price": "decimal"}
    assert "price" in reloaded.extraction.price_fields


def test_schema_mapper_validation_error_reported_cleanly(window: PlumbScoutMainWindow):
    mapper = window.schema_mapper
    mapper.load_html_text("<table><tr><td>P-1</td><td>-10.00</td></tr></table>")
    records = mapper.run_preview()
    assert records == []


def test_end_to_end_scan_diff_filter_and_export(window: PlumbScoutMainWindow, tmp_path: Path):
    html_file = tmp_path / "catalogue.html"
    html_file.write_text(DEMO_HTML_V1, encoding="utf-8")

    # Baseline scan
    window.scanner_panel.set_source(str(html_file))
    res1 = window.scanner_panel.trigger_scan(save=True)
    assert res1 is not None
    assert res1["saved"] is True
    assert res1["snapshot_id"]

    # Second scan with 1 changed (P-14: 26 -> 24), 1 added (P-30), 1 removed (P-20)
    html_file.write_text(DEMO_HTML_V2, encoding="utf-8")
    res2 = window.scanner_panel.trigger_scan(save=True)
    assert res2 is not None
    counts = res2["diff"]["counts"]
    assert counts["added"] == 1
    assert counts["changed"] == 1
    assert counts["removed"] == 1

    # Diff panel populated and exportable to JSON & CSV
    diff_json_path = tmp_path / "diff_export.json"
    diff_csv_path = tmp_path / "diff_export.csv"
    window.diff_panel.export_diff_to_file(str(diff_json_path), "json")
    window.diff_panel.export_diff_to_file(str(diff_csv_path), "csv")
    assert diff_json_path.exists()
    assert diff_csv_path.exists()
    diff_data = json.loads(diff_json_path.read_text(encoding="utf-8"))
    assert diff_data["counts"]["changed"] == 1
    csv_text = diff_csv_path.read_text(encoding="utf-8")
    assert "P-14" in csv_text
    assert "P-30" in csv_text
    assert "P-20" in csv_text

    # Snapshot history shows 2 snapshots and exports JSON/CSV
    window.history_panel.refresh_history()
    hist_json_path = tmp_path / "history_export.json"
    hist_csv_path = tmp_path / "history_export.csv"
    window.history_panel.export_history_to_file(str(hist_json_path), "json")
    window.history_panel.export_history_to_file(str(hist_csv_path), "csv")
    assert hist_json_path.exists()
    assert hist_csv_path.exists()
    hist_records = json.loads(hist_json_path.read_text(encoding="utf-8"))
    assert len(hist_records) >= 4
    assert "P-14" in hist_csv_path.read_text(encoding="utf-8")


def test_scanner_disallowed_url_handled_without_crash(window: PlumbScoutMainWindow):
    window.scanner_panel.set_source("https://blocked.evil.example/catalogue.html")
    res = window.scanner_panel.trigger_scan(save=False)
    assert res is None


def test_load_demo_example(window: PlumbScoutMainWindow):
    window.load_demo_example()
    assert window.tabs.count() == 4
