"""Milestone C tests: Selector Template Gallery, Schema Mapper Undo/Redo, and Diff Alert Threshold Rules."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings

from plumbscout.alerts import AlertRules, evaluate_diff_alerts
from plumbscout.diff_service import compute_detailed_diff
from plumbscout.gui import create_application
from plumbscout.templates import get_template, list_templates
from plumbscout.ui.main_window import PlumbScoutMainWindow


def _make_window(tmp_path: Path) -> PlumbScoutMainWindow:
    qsettings = QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat)
    return PlumbScoutMainWindow(
        settings=qsettings,
        providers_path=tmp_path / "providers.json",
        settings_path=tmp_path / "settings.json",
    )


def test_builtin_templates_extract_cleanly():
    from plumbscout.extraction import Extractor

    templates = list_templates()
    assert len(templates) >= 5
    for tmpl in templates:
        ext = Extractor(tmpl.to_extraction_config())
        records = ext.extract_table(tmpl.sample_html)
        assert len(records) >= 2


def test_template_gallery_dialog_filters_and_applies_to_schema_mapper(tmp_path: Path):
    app = create_application(["plumbscout-test"])
    win = _make_window(tmp_path)
    try:
        dlg = win.schema_mapper.create_template_gallery()
        assert dlg.apply_filter("multi-currency") == 1
        assert dlg.select_template("multi_currency") is True
        applied = dlg.apply_selected()
        assert applied is not None
        assert applied.id == "multi_currency"

        cfg = win.schema_mapper.get_config()
        assert set(cfg.extraction.schema.keys()) == {"sku", "currency", "price"}
        assert cfg.extraction.unique_key_fields == {"sku", "currency"}
        assert win.schema_mapper.extracted_table.rowCount() == 3
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()


def test_schema_mapper_undo_and_redo_for_edits_and_templates(tmp_path: Path):
    app = create_application(["plumbscout-test"])
    win = _make_window(tmp_path)
    try:
        mapper = win.schema_mapper
        assert mapper.schema_table.rowCount() == 2
        assert mapper.can_undo() is False

        # Add a field -> 3 rows, undo -> 2 rows, redo -> 3 rows
        mapper._on_add_field()
        assert mapper.schema_table.rowCount() == 3
        assert mapper.can_undo() is True

        mapper.undo()
        assert mapper.schema_table.rowCount() == 2
        assert mapper.can_redo() is True

        mapper.redo()
        assert mapper.schema_table.rowCount() == 3

        # Apply a 4-field template -> undo restores 3 rows
        tmpl = get_template("hardware_bom")
        assert tmpl is not None
        mapper.apply_template(tmpl, load_sample_html=False)
        assert mapper.schema_table.rowCount() == 4
        assert "part_number" in mapper.get_config().extraction.schema

        mapper.undo()
        assert mapper.schema_table.rowCount() == 3
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()


def test_alert_rules_evaluate_price_spike_drop_and_removals():
    prev = [
        {"unique_key": "P-UP", "data": {"sku": "P-UP", "price": "100.00"}},
        {"unique_key": "P-DOWN", "data": {"sku": "P-DOWN", "price": "100.00"}},
        {"unique_key": "P-GONE", "data": {"sku": "P-GONE", "price": "50.00"}},
    ]
    curr = [
        {"unique_key": "P-UP", "data": {"sku": "P-UP", "price": "125.00"}},    # +25%
        {"unique_key": "P-DOWN", "data": {"sku": "P-DOWN", "price": "70.00"}},  # -30%
    ]
    diff = compute_detailed_diff(curr, prev, price_fields=["price"])
    rules = AlertRules(
        enabled=True,
        max_price_increase_pct=10.0,
        max_price_decrease_pct=20.0,
        max_removed_count=1,
    )
    violations = evaluate_diff_alerts(diff, rules)
    rule_names = {v.rule for v in violations}
    assert rule_names == {"max_price_increase_pct", "max_price_decrease_pct", "max_removed_count"}

    # Disabled rules produce zero violations
    assert evaluate_diff_alerts(diff, AlertRules(enabled=False)) == []


def test_diff_panel_alert_banner_and_qsettings_persistence(tmp_path: Path):
    app = create_application(["plumbscout-test"])
    win1 = _make_window(tmp_path)
    prev = [{"unique_key": "P-1", "data": {"sku": "P-1", "price": "10.00"}}]
    curr = [{"unique_key": "P-1", "data": {"sku": "P-1", "price": "15.00"}}]  # +50%
    diff = compute_detailed_diff(curr, prev, price_fields=["price"])

    win1.diff_panel.set_alert_rules(AlertRules(enabled=True, max_price_increase_pct=15.0, max_price_decrease_pct=25.0, max_removed_count=2))
    win1.diff_panel.set_diff_result(diff)
    assert len(win1.diff_panel.current_alerts()) == 1
    assert "1 violation" in win1.diff_panel.alert_banner.text()

    # Raising threshold above +50% clears the alert live
    win1.diff_panel.spin_max_increase_pct.setValue(60.0)
    assert len(win1.diff_panel.current_alerts()) == 0
    assert "0 threshold violations" in win1.diff_panel.alert_banner.text()

    win1.close()
    win1.deleteLater()
    app.processEvents()

    # Reopen window and confirm saved AlertRules (60.0%) restored from QSettings
    win2 = _make_window(tmp_path)
    try:
        restored = win2.diff_panel.get_alert_rules()
        assert restored.max_price_increase_pct == 60.0
        assert restored.max_removed_count == 2
    finally:
        win2.close()
        win2.deleteLater()
        app.processEvents()
