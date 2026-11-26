"""Main window for the PlumbScout 1.0.0 native PySide6 Qt 6 desktop application."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QStatusBar,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..config import ConfigValidationError, PlumbScoutConfig, create_default_config
from ..providers import sync_provider_summary
from .diff_panel import DiffPanelWidget
from .history_panel import HistoryPanelWidget
from .scanner_panel import ScannerPanelWidget
from .schema_mapper import SchemaMapperWidget


class PlumbScoutMainWindow(QMainWindow):
    """Top-level Qt 6 window uniting schema mapping, scanning, price diffing, and history."""

    TAB_SCHEMA = 0
    TAB_SCANNER = 1
    TAB_DIFF = 2
    TAB_HISTORY = 3

    def __init__(
        self,
        config: Optional[PlumbScoutConfig] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._config: PlumbScoutConfig = config or create_default_config()

        self.setWindowTitle(f"PlumbScout {__version__} — Supplier Catalogue Diff & Scanner")
        self.resize(1240, 820)
        self.setMinimumSize(960, 640)

        self._build_ui()
        self._build_menus_and_toolbar()
        self._connect_signals()
        self.apply_config(self._config)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)

        self.tabs = QTabWidget(central)
        self.tabs.setDocumentMode(True)

        self.schema_mapper = SchemaMapperWidget(self)
        self.scanner_panel = ScannerPanelWidget(self)
        self.diff_panel = DiffPanelWidget(self)
        self.history_panel = HistoryPanelWidget(self)

        self.tabs.addTab(self.schema_mapper, "1. Schema Mapper")
        self.tabs.addTab(self.scanner_panel, "2. Allowlist & Cache Scanner")
        self.tabs.addTab(self.diff_panel, "3. Price Diff Table")
        self.tabs.addTab(self.history_panel, "4. Snapshot History & Export")

        layout.addWidget(self.tabs)
        self.setCentralWidget(central)

        status_bar = QStatusBar(self)
        self._status_label = QLabel("Ready — Load an HTML catalogue or run a scan.", self)
        status_bar.addWidget(self._status_label, 1)
        self._provider_label = QLabel("", self)
        status_bar.addPermanentWidget(self._provider_label)
        self._version_label = QLabel(f"PlumbScout v{__version__}", self)
        status_bar.addPermanentWidget(self._version_label)
        self.setStatusBar(status_bar)
        self.sync_plumbcenter_providers()

    def _build_menus_and_toolbar(self) -> None:
        menu_bar = self.menuBar()

        # File menu
        file_menu = menu_bar.addMenu("&File")

        self.action_open_html = QAction("Open &HTML Catalogue...", self)
        self.action_open_html.setShortcut(QKeySequence.StandardKey.Open)
        self.action_open_html.triggered.connect(self._on_open_html_dialog)
        file_menu.addAction(self.action_open_html)

        self.action_load_config = QAction("&Load Config JSON...", self)
        self.action_load_config.triggered.connect(self._on_load_config_dialog)
        file_menu.addAction(self.action_load_config)

        self.action_save_config = QAction("&Save Config JSON...", self)
        self.action_save_config.setShortcut(QKeySequence.StandardKey.Save)
        self.action_save_config.triggered.connect(self._on_save_config_dialog)
        file_menu.addAction(self.action_save_config)

        file_menu.addSeparator()

        self.action_load_demo = QAction("Load &Demo Fixture", self)
        self.action_load_demo.triggered.connect(self.load_demo_example)
        file_menu.addAction(self.action_load_demo)

        file_menu.addSeparator()

        self.action_quit = QAction("&Quit", self)
        self.action_quit.setShortcut(QKeySequence.StandardKey.Quit)
        self.action_quit.triggered.connect(self.close)
        file_menu.addAction(self.action_quit)

        # Actions menu
        actions_menu = menu_bar.addMenu("&Scan")

        self.action_run_scan = QAction("&Run Scan && Save Snapshot", self)
        self.action_run_scan.setShortcut(QKeySequence("Ctrl+R"))
        self.action_run_scan.triggered.connect(self._on_toolbar_scan)
        actions_menu.addAction(self.action_run_scan)

        self.action_refresh_history = QAction("Refresh &History", self)
        self.action_refresh_history.setShortcut(QKeySequence("F5"))
        self.action_refresh_history.triggered.connect(self.history_panel.refresh_history)
        actions_menu.addAction(self.action_refresh_history)

        self.action_sync_providers = QAction("Sync &PlumbCenter Providers", self)
        self.action_sync_providers.triggered.connect(self._on_sync_providers_clicked)
        actions_menu.addAction(self.action_sync_providers)

        # Help menu
        help_menu = menu_bar.addMenu("&Help")
        self.action_about = QAction("&About PlumbScout", self)
        self.action_about.triggered.connect(self._on_about)
        help_menu.addAction(self.action_about)

        # Toolbar
        toolbar = QToolBar("Main Toolbar", self)
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toolbar.addAction(self.action_open_html)
        toolbar.addAction(self.action_load_demo)
        toolbar.addSeparator()
        toolbar.addAction(self.action_run_scan)
        toolbar.addAction(self.action_refresh_history)
        self.addToolBar(toolbar)

    def _connect_signals(self) -> None:
        self.schema_mapper.set_config_provider(self._build_merged_config)
        self.schema_mapper.configChanged.connect(self._on_schema_config_changed)
        self.schema_mapper.fullConfigLoaded.connect(self.apply_config)
        self.scanner_panel.scanCompleted.connect(self._on_scan_completed)
        self.history_panel.compareRequested.connect(self._on_history_compare_requested)

    def closeEvent(self, event) -> None:
        """Ensure any running background scan thread finishes cleanly before C++ teardown."""
        self.hide()
        self.scanner_panel.wait_for_active_scan()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Public / Testable Coordination Methods
    # ------------------------------------------------------------------
    @property
    def current_config(self) -> PlumbScoutConfig:
        """Return the active merged PlumbScoutConfig."""
        return self._build_merged_config()

    def apply_config(self, config: PlumbScoutConfig) -> None:
        """Propagate a PlumbScoutConfig to all panels."""
        self._config = config
        self.schema_mapper.set_config(config)
        self.scanner_panel.set_config(config)
        self.history_panel.set_config(config)
        self.history_panel.refresh_history()
        self.set_status("Configuration applied.")

    def load_config_file(self, path: str | Path) -> PlumbScoutConfig:
        """Load configuration from a JSON file and apply it to all panels."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        cfg = PlumbScoutConfig.from_dict(data)
        self.apply_config(cfg)
        self.set_status(f"Loaded configuration: {Path(path).name}")
        return cfg

    def load_demo_example(self) -> None:
        """Load the bundled example/catalogue.html and example config into the UI."""
        repo_root = Path(__file__).resolve().parents[2]
        example_html = repo_root / "example" / "catalogue.html"
        example_cfg = repo_root / "example" / "plumbscout.example.json"

        if example_cfg.exists():
            try:
                self.load_config_file(example_cfg)
            except (OSError, ValueError, ConfigValidationError):
                pass
        if example_html.exists():
            self.schema_mapper.load_html_file(str(example_html))
            self.scanner_panel.set_source(str(example_html))
            self.schema_mapper.run_preview()
            self.set_status(f"Loaded demo catalogue: {example_html.name}")
        else:
            demo_html = (
                "<table>"
                "<tr><td>P-14</td><td>24.00</td></tr>"
                "<tr><td>P-20</td><td>32.50</td></tr>"
                "</table>"
            )
            self.schema_mapper.load_html_text(demo_html)
            self.schema_mapper.run_preview()
            self.set_status("Loaded built-in demo HTML table.")

    def set_status(self, message: str) -> None:
        """Update the bottom status bar text."""
        self._status_label.setText(message)

    def sync_plumbcenter_providers(self, path: Optional[str | Path] = None) -> Dict[str, Any]:
        """Read shared PlumbCenter provider metadata and update the status bar indicator."""
        try:
            summary = sync_provider_summary(path)
        except Exception:
            summary = {
                "path": str(path or ""),
                "found": False,
                "enabled_ids": [],
                "active": None,
                "label": "PlumbCenter: Unavailable",
            }
        self._provider_summary = summary
        self._provider_label.setText(summary["label"])
        return summary

    def _on_sync_providers_clicked(self) -> None:
        summary = self.sync_plumbcenter_providers()
        self.set_status(f"Synced {summary['label']} ({summary['path']})")

    # ------------------------------------------------------------------
    # Internal Slots
    # ------------------------------------------------------------------
    def _build_merged_config(self) -> PlumbScoutConfig:
        """Merge extraction schema from SchemaMapper with retrieval/snapshot from ScannerPanel."""
        try:
            schema_cfg = self.schema_mapper.get_config()
        except Exception:
            schema_cfg = self._config

        settings = self.scanner_panel.get_retrieval_and_snapshot_settings()
        merged_dict: Dict[str, Any] = {
            "schema": dict(schema_cfg.extraction.schema),
            "required_fields": sorted(schema_cfg.extraction.required_fields),
            "price_fields": sorted(schema_cfg.extraction.price_fields),
            "unique_key_fields": sorted(schema_cfg.extraction.unique_key_fields),
            "column_indexes": dict(schema_cfg.extraction.column_indexes),
            "allowlist": settings.get("allowlist", sorted(self._config.retrieval.allowlist)),
            "max_redirects": settings.get("max_redirects", self._config.retrieval.max_redirects),
            "pacing_delay": settings.get("pacing_delay", self._config.retrieval.pacing_delay),
            "cache_dir": settings.get("cache_dir", str(self._config.retrieval.cache_dir or "")),
            "history_dir": settings.get("history_dir", str(self._config.snapshot.history_dir)),
            "export_formats": sorted(self._config.snapshot.export_formats),
            "deterministic_reporting": self._config.snapshot.deterministic_reporting,
        }
        self._config = PlumbScoutConfig.from_dict(merged_dict)
        return self._config

    def _on_schema_config_changed(self, cfg: PlumbScoutConfig) -> None:
        # Merge ONLY extraction fields from cfg with live scanner retrieval/snapshot settings
        settings = self.scanner_panel.get_retrieval_and_snapshot_settings()
        merged_dict: Dict[str, Any] = {
            "schema": dict(cfg.extraction.schema),
            "required_fields": sorted(cfg.extraction.required_fields),
            "price_fields": sorted(cfg.extraction.price_fields),
            "unique_key_fields": sorted(cfg.extraction.unique_key_fields),
            "column_indexes": dict(cfg.extraction.column_indexes),
            "allowlist": settings.get("allowlist", sorted(self._config.retrieval.allowlist)),
            "max_redirects": settings.get("max_redirects", self._config.retrieval.max_redirects),
            "pacing_delay": settings.get("pacing_delay", self._config.retrieval.pacing_delay),
            "cache_dir": settings.get("cache_dir", str(self._config.retrieval.cache_dir or "")),
            "history_dir": settings.get("history_dir", str(self._config.snapshot.history_dir)),
            "export_formats": sorted(self._config.snapshot.export_formats),
            "deterministic_reporting": self._config.snapshot.deterministic_reporting,
        }
        try:
            merged = PlumbScoutConfig.from_dict(merged_dict)
        except ConfigValidationError as exc:
            self.set_status(f"Config error: {exc}")
            return
        self._config = merged
        self.schema_mapper._base_config = merged
        self.scanner_panel.set_extraction_config(merged.extraction)
        self.history_panel.set_config(merged)
        self.set_status(
            f"Schema updated ({len(merged.extraction.schema)} fields, "
            f"keys: {', '.join(sorted(merged.extraction.unique_key_fields))})."
        )

    def _on_scan_completed(self, result: Dict[str, Any]) -> None:
        diff = result.get("diff")
        if diff:
            self.diff_panel.set_diff_result(diff)
            counts = diff.get("counts", {})
            self.set_status(
                f"Scan complete — Added: {counts.get('added', 0)}, "
                f"Changed: {counts.get('changed', 0)}, "
                f"Removed: {counts.get('removed', 0)}."
            )
            self.tabs.setCurrentIndex(self.TAB_DIFF)
        if result.get("saved"):
            try:
                merged = self._build_merged_config()
                self.history_panel.set_config(merged)
            except ConfigValidationError:
                settings = self.scanner_panel.get_retrieval_and_snapshot_settings()
                if settings.get("history_dir"):
                    self.history_panel.set_history_dir(settings["history_dir"])
            self.history_panel.refresh_history()

    def _on_history_compare_requested(self, diff_result: Dict[str, Any]) -> None:
        self.diff_panel.set_diff_result(diff_result)
        counts = diff_result.get("counts", {})
        self.set_status(
            f"Snapshot comparison — Added: {counts.get('added', 0)}, "
            f"Changed: {counts.get('changed', 0)}, "
            f"Removed: {counts.get('removed', 0)}."
        )
        self.tabs.setCurrentIndex(self.TAB_DIFF)

    def _on_toolbar_scan(self) -> None:
        try:
            merged = self._build_merged_config()
            self.scanner_panel.set_config(merged)
        except ConfigValidationError as exc:
            self.set_status(f"Config error: {exc}")
            return
        self.tabs.setCurrentIndex(self.TAB_SCANNER)
        self.scanner_panel.start_scan_async(save=True)

    def _on_open_html_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open HTML Catalogue", "", "HTML Files (*.html *.htm);;All Files (*)"
        )
        if path:
            self.schema_mapper.load_html_file(path)
            self.scanner_panel.set_source(path)
            self.tabs.setCurrentIndex(self.TAB_SCHEMA)
            self.set_status(f"Loaded HTML: {Path(path).name}")

    def _on_load_config_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Load PlumbScout Configuration", "", "JSON Files (*.json);;All Files (*)"
        )
        if path:
            try:
                self.load_config_file(path)
            except Exception as exc:
                QMessageBox.warning(self, "Invalid Configuration", str(exc))

    def _on_save_config_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save PlumbScout Configuration", "plumbscout.json", "JSON Files (*.json)"
        )
        if path:
            try:
                merged = self._build_merged_config()
                self.schema_mapper.set_config(merged)
                self.schema_mapper.save_config_to_file(path)
                self.set_status(f"Saved configuration: {Path(path).name}")
            except Exception as exc:
                QMessageBox.warning(self, "Save Failed", str(exc))

    def _on_about(self) -> None:
        QMessageBox.about(
            self,
            "About PlumbScout",
            f"<b>PlumbScout {__version__}</b><br>"
            "Native Qt 6 desktop application for structured HTML table extraction, "
            "permitted catalogue scanning, and supplier price change detection.<br><br>"
            "Built by Plumbnote (MIT License).",
        )
