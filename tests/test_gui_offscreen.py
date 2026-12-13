"""Offscreen PySide6 Qt 6 GUI tests for PlumbScout desktop application.

Run with: QT_QPA_PLATFORM=offscreen pytest tests/test_gui_offscreen.py -v
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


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
    win.deleteLater()
    qapp.processEvents()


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
    hist_snapshots = json.loads(hist_json_path.read_text(encoding="utf-8"))
    assert len(hist_snapshots) == 2  # one entry per snapshot, each keeping its id
    assert sum(len(s["records"]) for s in hist_snapshots) >= 4
    assert "P-14" in hist_csv_path.read_text(encoding="utf-8")


def test_scanner_disallowed_url_handled_without_crash(window: PlumbScoutMainWindow):
    window.scanner_panel.set_source("https://blocked.evil.example/catalogue.html")
    res = window.scanner_panel.trigger_scan(save=False)
    assert res is None


def test_load_demo_example(window: PlumbScoutMainWindow):
    window.load_demo_example()
    assert window.tabs.count() == 4


def test_b2_clear_cache_preserves_unrelated_files_and_empty_dir_noop(window: PlumbScoutMainWindow, tmp_path: Path):
    cache_dir = tmp_path / "mixed_cache"
    cache_dir.mkdir()
    # Unrelated user files that MUST survive
    (cache_dir / "invoice.pdf").write_bytes(b"%PDF-1.4")
    (cache_dir / "notes.txt").write_text("keep me", encoding="utf-8")
    (cache_dir / "config.json").write_text("{}", encoding="utf-8")
    # Valid 64-hex SHA-256 cache file that SHOULD be removed
    cache_file = cache_dir / ("a" * 64 + ".json")
    cache_file.write_text('{"content": "<table></table>"}', encoding="utf-8")

    window.scanner_panel.cache_edit.setText(str(cache_dir))
    removed = window.scanner_panel.clear_cache()
    assert removed == 1
    assert not cache_file.exists()
    assert (cache_dir / "invoice.pdf").exists()
    assert (cache_dir / "notes.txt").exists()
    assert (cache_dir / "config.json").exists()

    # Empty cache_dir does not report success
    window.scanner_panel.cache_edit.setText("")
    removed_empty = window.scanner_panel.clear_cache()
    assert removed_empty == 0
    assert "skipped" in window.scanner_panel.log.toPlainText().lower()


def test_b3_editing_schema_preserves_scanner_settings_and_saves_merged(window: PlumbScoutMainWindow, tmp_path: Path):
    custom_cache = str(tmp_path / "custom_cache")
    custom_history = str(tmp_path / "custom_history")
    window.scanner_panel.allowlist.clear()
    window.scanner_panel.allowlist.addItem("supplier.example.org")
    window.scanner_panel.spin_pacing.setValue(5.0)
    window.scanner_panel.cache_edit.setText(custom_cache)
    window.scanner_panel.history_edit.setText(custom_history)

    # Toggle a schema checkbox (triggers _on_schema_config_changed)
    cb = window.schema_mapper._checkbox_at(1, 3)
    cb.setChecked(not cb.isChecked())

    settings = window.scanner_panel.get_retrieval_and_snapshot_settings()
    assert settings["allowlist"] == ["supplier.example.org"]
    assert settings["pacing_delay"] == 5.0
    assert settings["cache_dir"] == custom_cache
    assert settings["history_dir"] == custom_history

    # Schema tab Save Config JSON must persist the live merged settings
    saved_cfg = tmp_path / "merged.json"
    window.schema_mapper.save_config_to_file(str(saved_cfg))
    data = json.loads(saved_cfg.read_text(encoding="utf-8"))
    assert data["allowlist"] == ["supplier.example.org"]
    assert data["pacing_delay"] == 5.0
    # Saved relative to the config file's folder so the config stays portable.
    assert (saved_cfg.parent / data["history_dir"]).resolve() == Path(custom_history).resolve()


def test_b4_history_compare_uses_configured_non_default_price_field(qapp, tmp_path: Path):
    cfg = PlumbScoutConfig.from_dict(
        {
            "schema": {"sku": "str", "unit_cost": "decimal"},
            "required_fields": ["sku", "unit_cost"],
            "price_fields": ["unit_cost"],
            "unique_key_fields": ["sku"],
            "column_indexes": {},
            "allowlist": [],
            "max_redirects": 3,
            "pacing_delay": 0.0,
            "cache_dir": str(tmp_path / "cache"),
            "history_dir": str(tmp_path / "history"),
            "export_formats": ["json", "csv"],
            "deterministic_reporting": True,
        }
    )
    win = create_main_window(config=cfg)
    try:
        html_file = tmp_path / "cat.html"
        html_file.write_text("<table><tr><td>A-1</td><td>10.00</td></tr></table>", encoding="utf-8")
        win.scanner_panel.set_source(str(html_file))
        res1 = win.scanner_panel.trigger_scan(save=True)
        assert res1 is not None

        html_file.write_text("<table><tr><td>A-1</td><td>12.50</td></tr></table>", encoding="utf-8")
        res2 = win.scanner_panel.trigger_scan(save=True)
        assert res2 is not None

        win.history_panel.refresh_history()
        assert win.history_panel.snapshots_table.rowCount() == 2
        win.history_panel.snapshots_table.selectAll()
        diff = win.history_panel.compare_selected_snapshots()
        assert diff is not None
        assert len(diff["rows"]) == 1
        assert "unit_cost" in diff["rows"][0]["price_deltas"]
        assert diff["rows"][0]["price_deltas"]["unit_cost"]["delta"] == "2.5"
        assert diff["rows"][0]["price_deltas"]["unit_cost"]["percent"] == 25.0
    finally:
        win.close()
        win.deleteLater()
        qapp.processEvents()


def test_b5_csv_exports_have_clean_line_endings_and_sanitize_formulas(window: PlumbScoutMainWindow, tmp_path: Path):
    html_file = tmp_path / "formula.html"
    html_file.write_text(
        "<table><tr><td>=CMD|'/C calc'!A0</td><td>20.00</td></tr></table>",
        encoding="utf-8",
    )
    window.scanner_panel.set_source(str(html_file))
    res = window.scanner_panel.trigger_scan(save=True)
    assert res is not None

    diff_csv = tmp_path / "diff.csv"
    hist_csv = tmp_path / "hist.csv"
    window.diff_panel.export_diff_to_file(str(diff_csv), "csv")
    window.history_panel.export_history_to_file(str(hist_csv), "csv")

    diff_bytes = diff_csv.read_bytes()
    hist_bytes = hist_csv.read_bytes()
    assert b"\r\r\n" not in diff_bytes
    assert b"\r\r\n" not in hist_bytes
    assert b"'=CMD" in diff_bytes
    assert b"'=CMD" in hist_bytes


def test_b6_scan_runs_on_background_thread_and_toggles_buttons(window: PlumbScoutMainWindow, tmp_path: Path, monkeypatch):
    import threading
    from plumbscout.ui import scanner_panel as sp_mod

    main_thread_id = threading.get_ident()
    observed = {}
    orig_workflow = sp_mod.run_scan_workflow

    def wrapped_workflow(*args, **kwargs):
        observed["worker_thread_id"] = threading.get_ident()
        observed["btn_disabled_during_run"] = not window.scanner_panel.btn_scan_save.isEnabled()
        return orig_workflow(*args, **kwargs)

    monkeypatch.setattr(sp_mod, "run_scan_workflow", wrapped_workflow)
    html_file = tmp_path / "threaded.html"
    html_file.write_text(DEMO_HTML_V1, encoding="utf-8")
    window.scanner_panel.set_source(str(html_file))
    res = window.scanner_panel.trigger_scan(save=False)

    assert res is not None
    assert observed["worker_thread_id"] != main_thread_id
    assert observed["btn_disabled_during_run"] is True
    assert window.scanner_panel.btn_scan_save.isEnabled() is True


def test_small_non_utf8_html_handled_cleanly(window: PlumbScoutMainWindow, tmp_path: Path):
    bad_file = tmp_path / "latin1.html"
    bad_file.write_bytes(b"<table><tr><td>\x80</td></tr></table>")
    ok = window.schema_mapper.load_html_file(str(bad_file))
    assert ok is True  # Windows-1252 saved pages are decoded, with a visible warning
    assert "windows-1252" in window.schema_mapper.validation_label.text().lower()
    assert "€" in window.schema_mapper.html_editor.toPlainText()


def test_r1_schema_tab_load_config_applies_full_retrieval_and_snapshot_settings(
    window: PlumbScoutMainWindow, tmp_path: Path
):
    custom_cache = str(tmp_path / "r1_cache")
    custom_history = str(tmp_path / "r1_history")
    cfg_file = tmp_path / "r1_config.json"
    cfg_file.write_text(
        json.dumps(
            {
                "schema": {"sku": "str", "unit_cost": "decimal"},
                "required_fields": ["sku", "unit_cost"],
                "price_fields": ["unit_cost"],
                "unique_key_fields": ["sku"],
                "column_indexes": {},
                "allowlist": ["r1.supplier.example"],
                "max_redirects": 7,
                "pacing_delay": 3.5,
                "cache_dir": custom_cache,
                "history_dir": custom_history,
                "export_formats": ["json", "csv"],
                "deterministic_reporting": True,
            }
        ),
        encoding="utf-8",
    )

    window.schema_mapper.load_config_from_file(str(cfg_file))

    settings = window.scanner_panel.get_retrieval_and_snapshot_settings()
    assert settings["allowlist"] == ["r1.supplier.example"]
    assert settings["max_redirects"] == 7
    assert settings["pacing_delay"] == 3.5
    assert settings["cache_dir"] == custom_cache
    assert settings["history_dir"] == custom_history
    assert window.history_panel._config.extraction.price_fields == {"unit_cost"}


def test_r2_closing_window_during_active_scan_exits_cleanly(qapp, tmp_path: Path, monkeypatch):
    import time
    from plumbscout.ui import scanner_panel as sp_mod

    orig_workflow = sp_mod.run_scan_workflow

    def slow_workflow(*args, **kwargs):
        time.sleep(0.4)
        return orig_workflow(*args, **kwargs)

    monkeypatch.setattr(sp_mod, "run_scan_workflow", slow_workflow)
    cfg = PlumbScoutConfig.from_dict(
        {
            "schema": {"sku": "str", "price": "decimal"},
            "required_fields": ["sku", "price"],
            "price_fields": ["price"],
            "unique_key_fields": ["sku"],
            "allowlist": [],
            "pacing_delay": 0.0,
            "cache_dir": str(tmp_path / "c"),
            "history_dir": str(tmp_path / "h"),
        }
    )
    win = create_main_window(config=cfg)
    html_file = tmp_path / "slow.html"
    html_file.write_text(DEMO_HTML_V1, encoding="utf-8")
    win.scanner_panel.set_source(str(html_file))

    started = win.scanner_panel.start_scan_async(save=False)
    assert started is True
    assert win.scanner_panel.is_scanning() is True
    # Close immediately while worker thread is still sleeping — must not crash
    win.close()
    assert win.scanner_panel.is_scanning() is False
    win.deleteLater()
    qapp.processEvents()




def test_gui_rejects_redesigned_page_until_mass_removal_is_accepted(window: PlumbScoutMainWindow, tmp_path: Path):
    html_file = tmp_path / "catalogue.html"
    html_file.write_text(DEMO_HTML_V1, encoding="utf-8")
    panel = window.scanner_panel
    panel.set_source(str(html_file))
    assert panel.trigger_scan(save=True) is not None

    # Same page after a redesign: product names where the SKUs used to be.
    html_file.write_text("<table><tr><td>Valve</td><td>26.00</td></tr><tr><td>Pipe</td><td>32.50</td></tr></table>", encoding="utf-8")
    assert panel.trigger_scan(save=True) is None
    assert "Scan failed: 2 of 2 known products are missing" in panel.log.toPlainText()
    window.history_panel.refresh_history()
    assert window.history_panel.snapshots_table.rowCount() == 1

    panel.chk_allow_mass_removal.setChecked(True)
    accepted = panel.trigger_scan(save=True)
    assert accepted["diff"]["counts"]["removed"] == 2
    assert panel.chk_allow_mass_removal.isChecked() is False, "the override is for one scan only"


def test_diff_table_shows_only_what_changed_with_signed_deltas(window: PlumbScoutMainWindow):
    row = window.diff_panel._normalize_row({
        "status": "changed",
        "unique_key": "PIPE-15",
        "changed_fields": ["price"],
        "previous_data": {"sku": "PIPE-15", "name": "Copper Pipe", "price": "21.8"},
        "current_data": {"sku": "PIPE-15", "name": "Copper Pipe", "price": "24.9"},
        "price_deltas": {"price": {"delta": "3.1", "percent": 14.22}},
    })
    assert (row["previous"], row["current"]) == ("price: 21.8", "price: 24.9")
    assert (row["price_delta"], row["pct_change"]) == ("+3.10", "+14.22%")
    assert "Copper Pipe" in row["search"], "unchanged fields stay searchable"


def test_gui_keeps_retrieval_limits_from_a_loaded_config(window: PlumbScoutMainWindow, tmp_path: Path):
    path = tmp_path / "lan.json"
    path.write_text(json.dumps({"allow_private_hosts": True, "timeout": 7, "allowlist": ["10.0.0.5"]}), encoding="utf-8")
    window.load_config_file(path)
    assert window._build_merged_config().retrieval.limits()["allow_private_hosts"] is True
    assert window._build_merged_config().retrieval.timeout == 7


def test_loaded_config_alert_thresholds_reach_the_diff_panel(window: PlumbScoutMainWindow, tmp_path: Path):
    path = tmp_path / "alerts.json"
    path.write_text(json.dumps({"alerts": {"max_price_increase_pct": 5, "max_price_decrease_pct": 10,
                                           "max_removed_count": 2}}), encoding="utf-8")
    from plumbscout.alerts import AlertRules

    window.diff_panel.set_alert_rules(AlertRules())  # 10 / 20 / 1, whatever QSettings held
    window.load_config_file(path)
    rules = window.diff_panel.get_alert_rules()
    assert (rules.max_price_increase_pct, rules.max_price_decrease_pct, rules.max_removed_count) == (5.0, 10.0, 2)


def test_diff_table_shows_prices_as_money_and_missing_values_plainly(window: PlumbScoutMainWindow):
    row = window.diff_panel._normalize_row({
        "status": "changed",
        "unique_key": "TEE-22",
        "changed_fields": ["price", "price_currency"],
        "previous_data": {"sku": "TEE-22", "price": "6.9", "price_currency": "EUR"},
        "current_data": {"sku": "TEE-22", "price": None, "price_currency": None},
    }, ["price"])
    assert row["previous"] == "price: 6.90, price_currency: EUR"
    assert row["current"] == "price: (missing), price_currency: (missing)"


def test_diff_kpi_total_says_it_counts_products_in_the_scan(window: PlumbScoutMainWindow):
    window.diff_panel.set_diff_result({"rows": [], "counts": {"added": 1, "changed": 6, "removed": 1, "total": 10}})
    assert window.diff_panel.lbl_total.text() == "Products in scan: 10"


def test_history_shows_full_dates_and_money_prices(window: PlumbScoutMainWindow, tmp_path: Path):
    window.resize(1280, 800)
    window.show()
    html_file = tmp_path / "list.html"
    html_file.write_text("<table><tr><td>P-14</td><td>26.5</td></tr><tr><td>P-20</td><td>32</td></tr></table>",
                         encoding="utf-8")
    window.scanner_panel.set_source(str(html_file))
    assert window.scanner_panel.trigger_scan(save=True) is not None
    history = window.history_panel
    history.refresh_history()
    window.tabs.setCurrentIndex(window.TAB_HISTORY)
    window.repaint()
    table = history.snapshots_table
    assert table.columnWidth(1) >= table.sizeHintForColumn(1), "Created At must not be elided"
    recs = history.records_table
    col = [recs.horizontalHeaderItem(c).text() for c in range(recs.columnCount())].index("price")
    prices = {recs.item(r, col).text() for r in range(recs.rowCount())}
    assert prices == {"26.50", "32.00"}


def test_first_scan_is_reported_as_a_baseline_and_a_failed_scan_updates_the_status(
    window: PlumbScoutMainWindow, tmp_path: Path
):
    panel = window.scanner_panel
    html_file = tmp_path / "list.html"
    html_file.write_text(DEMO_HTML_V1, encoding="utf-8")
    panel.set_source(str(html_file))
    assert panel.trigger_scan(save=True) is not None
    assert "first snapshot, 2 products saved as the baseline" in panel.log.toPlainText()
    assert "added=2" not in panel.log.toPlainText()
    assert window._status_label.text().startswith("Baseline saved: 2 products")

    html_file.write_text("<html><body>Back soon.</body></html>", encoding="utf-8")
    assert panel.trigger_scan(save=True) is None
    assert window._status_label.text().startswith("Scan failed:")


def test_empty_allowlist_is_explained(window: PlumbScoutMainWindow):
    panel = window.scanner_panel
    window.show()
    window.tabs.setCurrentIndex(window.TAB_SCANNER)
    panel.allowlist.clear()
    assert panel.allowlist_hint.isVisible()
    assert "Local HTML files always work" in panel.allowlist_hint.text()
    panel.add_domain("supplier.example.com")
    assert not panel.allowlist_hint.isVisible()


def test_a_bad_alerts_block_stays_visible_after_loading(window: PlumbScoutMainWindow, tmp_path: Path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"alerts": {"max_removed_count": "5"}}), encoding="utf-8")
    window.load_config_file(path)
    assert window._status_label.text().startswith("Config error:")
