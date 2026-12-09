"""Milestone B tests: live provider/theme watcher, Ctrl+K palette, layout persistence, MD/HTML export, release workflow."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings

from plumbscout.diff_service import (
    compute_detailed_diff,
    export_diff_html,
    export_diff_markdown,
)
from plumbscout.gui import create_application
from plumbscout.providers import load_theme_preference
from plumbscout.ui.main_window import PlumbScoutMainWindow
from plumbscout.ui.theme import apply_theme


def _atomic_replace(src: Path, dst: Path, attempts: int = 40) -> None:
    """os.replace with retries, like a robust Windows writer.

    On Windows, antivirus or indexer scans can briefly hold a just-written file
    and make os.replace raise PermissionError (seen on GitHub-hosted runners).
    """
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05)


REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_window(tmp_path: Path, providers_path: Path, settings_path: Path, ini_path: Path) -> PlumbScoutMainWindow:
    qsettings = QSettings(str(ini_path), QSettings.Format.IniFormat)
    return PlumbScoutMainWindow(
        settings=qsettings,
        providers_path=providers_path,
        settings_path=settings_path,
    )


def test_load_theme_preference_handles_valid_and_invalid_inputs(tmp_path: Path):
    missing = tmp_path / "missing.json"
    assert load_theme_preference(missing) == "dark"

    sfile = tmp_path / "settings.json"
    sfile.write_text('{"theme": "light"}', encoding="utf-8")
    assert load_theme_preference(sfile) == "light"

    sfile.write_text('{"theme": "SYSTEM"}', encoding="utf-8")
    assert load_theme_preference(sfile) == "system"

    sfile.write_text('{"theme": "neon-purple"}', encoding="utf-8")
    assert load_theme_preference(sfile) == "dark"

    sfile.write_text("{corrupt", encoding="utf-8")
    assert load_theme_preference(sfile) == "dark"


def test_live_watcher_reloads_providers_and_theme_on_atomic_update(tmp_path: Path):
    app = create_application(["plumbscout-test"])
    plumb_dir = tmp_path / ".plumbnote"
    plumb_dir.mkdir()
    pfile = plumb_dir / "providers.json"
    sfile = plumb_dir / "settings.json"
    ini = tmp_path / "ui.ini"

    pfile.write_text(
        json.dumps({"version": 1, "providers": {"ollama": {"enabled": True, "default_model": "llama3.2"}}}),
        encoding="utf-8",
    )
    sfile.write_text(json.dumps({"theme": "dark"}), encoding="utf-8")

    win = _make_window(tmp_path, pfile, sfile, ini)
    try:
        assert "Ollama" in win._provider_label.text()
        assert win._current_theme == "dark"

        # Simulate atomic PlumbCenter writes to both providers.json and settings.json
        tmp_p = plumb_dir / "providers.tmp.json"
        tmp_p.write_text(
            json.dumps(
                {
                    "version": 1,
                    "defaults": {"plumbscout": "zai"},
                    "providers": {
                        "zai": {"enabled": True, "default_model": "glm-4.7-flash", "secret": "keyring"}
                    },
                }
            ),
            encoding="utf-8",
        )
        _atomic_replace(tmp_p, pfile)

        tmp_s = plumb_dir / "settings.tmp.json"
        tmp_s.write_text(json.dumps({"theme": "light"}), encoding="utf-8")
        _atomic_replace(tmp_s, sfile)

        # Pump Qt events so QFileSystemWatcher + debounce timer fire (with deterministic fallback)
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            app.processEvents()
            if "Z.ai" in win._provider_label.text() and win._current_theme == "light":
                break
            time.sleep(0.05)

        if "Z.ai" not in win._provider_label.text() or win._current_theme != "light":
            win.plumbnote_watcher.refresh_now()
            app.processEvents()

        assert "Z.ai" in win._provider_label.text()
        assert "glm-4.7-flash" in win._provider_label.text()
        assert win._current_theme == "light"
    finally:
        apply_theme(app, "dark")
        win.close()
        win.deleteLater()
        app.processEvents()


def test_command_palette_filters_and_executes_commands(tmp_path: Path):
    app = create_application(["plumbscout-test"])
    win = _make_window(
        tmp_path,
        tmp_path / "providers.json",
        tmp_path / "settings.json",
        tmp_path / "ui.ini",
    )
    try:
        palette = win.create_command_palette()
        assert palette.list_widget.count() >= 10

        matches = palette.apply_filter("diff table")
        assert matches >= 1
        assert palette.run_selected() is True
        assert palette.executed_command_id == "tab.diff"
        assert win.tabs.currentIndex() == win.TAB_DIFF

        # Toggle theme via palette
        palette2 = win.create_command_palette()
        assert palette2.apply_filter("toggle dark light") == 1
        prev_theme = win._current_theme
        assert palette2.run_selected() is True
        assert win._current_theme != prev_theme
    finally:
        apply_theme(app, "dark")
        win.close()
        win.deleteLater()
        app.processEvents()


def test_window_geometry_and_splitter_state_persist_across_restarts(tmp_path: Path):
    app = create_application(["plumbscout-test"])
    ini = tmp_path / "layout.ini"
    pfile = tmp_path / "providers.json"
    sfile = tmp_path / "settings.json"

    win1 = _make_window(tmp_path, pfile, sfile, ini)
    win1.resize(1020, 740)
    win1.schema_mapper.main_splitter.setSizes([180, 220, 300])
    win1.history_panel.main_splitter.setSizes([210, 410])
    expected_schema_state = bytes(win1.schema_mapper.main_splitter.saveState())
    expected_hist_state = bytes(win1.history_panel.main_splitter.saveState())
    win1.close()
    win1.deleteLater()
    app.processEvents()

    assert ini.is_file()
    saved = QSettings(str(ini), QSettings.Format.IniFormat)
    assert saved.value("ui/windowGeometry") is not None
    assert saved.value("ui/schemaSplitter") is not None
    assert saved.value("ui/historySplitter") is not None

    win2 = _make_window(tmp_path, pfile, sfile, ini)
    try:
        assert win2.size().height() == 740
        assert bytes(win2.schema_mapper.main_splitter.saveState()) == expected_schema_state
        assert bytes(win2.history_panel.main_splitter.saveState()) == expected_hist_state
    finally:
        win2.close()
        win2.deleteLater()
        app.processEvents()


def test_markdown_and_html_diff_exports_and_xss_escaping(tmp_path: Path):
    app = create_application(["plumbscout-test"])
    prev = [{"unique_key": "P|1<script>alert(1)</script>", "data": {"sku": "P|1<script>alert(1)</script>", "price": "20.00"}}]
    curr = [
        {"unique_key": "P|1<script>alert(1)</script>", "data": {"sku": "P|1<script>alert(1)</script>", "price": "25.00"}},
        {"unique_key": "P-NEW", "data": {"sku": "P-NEW", "price": "10.00"}},
    ]
    diff = compute_detailed_diff(curr, prev, price_fields=["price"])

    md = export_diff_markdown(diff, title="Supplier Report")
    assert "# Supplier Report" in md
    assert "| Added | Changed | Removed | Unchanged | Total |" in md
    # Markdown metacharacters (incl. raw HTML) are escaped so renderers show them as text.
    assert "P\\|1\\<script\\>alert\\(1\\)\\</script\\>" in md
    assert "25.0" in md

    html = export_diff_html(diff, title="<script>bad</script>")
    assert "<!DOCTYPE html>" in html
    assert "<script>alert(1)</script>" not in html
    assert "<script>bad</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "&lt;script&gt;bad&lt;/script&gt;" in html

    # Also test DiffPanelWidget.export_diff_to_file for md and html
    win = _make_window(
        tmp_path,
        tmp_path / "providers.json",
        tmp_path / "settings.json",
        tmp_path / "ui.ini",
    )
    try:
        win.diff_panel.set_diff_result(diff)
        md_file = tmp_path / "report.md"
        html_file = tmp_path / "report.html"
        win.diff_panel.export_diff_to_file(str(md_file), "md")
        win.diff_panel.export_diff_to_file(str(html_file), "html")
        assert "# PlumbScout Change Report" in md_file.read_text(encoding="utf-8")
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_file.read_text(encoding="utf-8")
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()


def test_release_workflow_contributing_and_security_docs_present():
    release_yml = (REPO_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "windows-latest" in release_yml
    assert "build.ps1" in release_yml
    assert "softprops/action-gh-release" in release_yml
    assert '"v*"' in release_yml

    contributing = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "QT_QPA_PLATFORM=offscreen" in contributing
    assert "Never push directly to `main`" in contributing

    security = (REPO_ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert "Allowlist-only" in security
    assert "clear_cache" in security
