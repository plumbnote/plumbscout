"""Main window for the PlumbScout native PySide6 Qt 6 desktop application."""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QByteArray, QSettings, Qt, Signal
from plumbnote_common.qt.widgets import Banner
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStatusBar,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..alerts import AlertRules
from ..config import ConfigValidationError, PlumbScoutConfig, config_to_dict, create_default_config, legacy_history_candidates, load_config
from ..providers import NO_AI_LABEL, load_theme_preference, sync_provider_summary
from .command_palette import CommandEntry, CommandPaletteDialog
from .diff_panel import DiffPanelWidget
from .guide_dialog import GuideDialog
from .history_panel import HistoryPanelWidget
from .plumbnote_watcher import PlumbnoteSyncWatcher
from .scanner_panel import ScannerPanelWidget
from .schema_mapper import SchemaMapperWidget
from . import theme
from .theme import apply_theme


class PlumbScoutMainWindow(QMainWindow):
    """Top-level Qt 6 window uniting schema mapping, scanning, price diffing, and history."""

    TAB_SCHEMA = 0
    TAB_SCANNER = 1
    TAB_DIFF = 2
    TAB_HISTORY = 3
    #: Sidebar label, page title, one line under it, Lucide icon; in tab order.
    PAGES = (
        ("Schema", "Schema", "Map the catalogue's columns to the fields PlumbScout compares.", "layout-grid"),
        ("Scanner", "Scanner", "Read a catalogue from a file or an allowed website and save a snapshot.", "search"),
        ("Price diff", "Price diff", "What changed since the previous snapshot, checked against your alert rules.", "list-checks"),
        ("History", "History", "Every saved snapshot. Pick two to compare them.", "scroll-text"),
    )
    SETTING_UPDATE_CHECK = "updates/check_on_startup"
    SETTING_GUIDE_SHOWN = "guide/shown_on_first_run"

    #: Result of the background update check (a message for the status bar), delivered on the UI thread.
    updateChecked = Signal(str)

    def __init__(
        self,
        config: Optional[PlumbScoutConfig] = None,
        parent: Optional[QWidget] = None,
        *,
        settings: Optional[QSettings] = None,
        providers_path: Optional[str | Path] = None,
        settings_path: Optional[str | Path] = None,
    ) -> None:
        super().__init__(parent)
        self._config: PlumbScoutConfig = config or create_default_config()
        self._settings: QSettings = settings if settings is not None else QSettings("Plumbnote", "PlumbScout")
        self._providers_path = providers_path
        self._settings_path = settings_path
        self._current_theme: str = "dark"
        self._theme_mode: str = "dark"
        # The user's own config and alert rules while the demo workspace is open; None outside it.
        self._pre_demo: Optional[tuple] = None

        self.setWindowTitle(f"PlumbScout {__version__} — Supplier Catalogue Diff & Scanner")
        self.resize(1240, 820)
        self.setMinimumSize(960, 640)

        self._build_ui()
        self._build_menus_and_toolbar()
        self._connect_signals()
        self.apply_config(self._config)
        self.restore_ui_state()
        self._init_live_sync()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("centralRoot")
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._themed_icons: List[tuple] = []  # (widget, icon name, active?) re-tinted on theme change

        outer.addWidget(self._build_sidebar(central))

        content = QWidget(central)
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._build_page_header(content))
        banner_box = QWidget(content)
        banner_layout = QVBoxLayout(banner_box)
        banner_layout.setContentsMargins(24, 12, 24, 0)
        self.demo_banner = Banner("info", "", "Leave demo", banner_box)
        self.demo_banner.action_clicked.connect(self.leave_demo)
        banner_layout.addWidget(self.demo_banner)
        self.demo_banner.hide()
        column.addWidget(banner_box)

        self.tabs = QTabWidget(content)
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().hide()  # the sidebar is the navigation; the tab widget is the page stack

        self.schema_mapper = SchemaMapperWidget(self)
        self.scanner_panel = ScannerPanelWidget(self)
        self.diff_panel = DiffPanelWidget(self)
        self.history_panel = HistoryPanelWidget(self)
        for page, (label, *_rest) in zip(
                (self.schema_mapper, self.scanner_panel, self.diff_panel, self.history_panel), self.PAGES):
            page.layout().setContentsMargins(24, 16, 24, 16)
            self.tabs.addTab(page, label)

        page_box = QWidget(content)
        page_layout = QVBoxLayout(page_box)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.addWidget(self.tabs)
        column.addWidget(page_box, 1)
        outer.addWidget(content, 1)
        self.setCentralWidget(central)
        self.tabs.currentChanged.connect(self._on_page_changed)

        status_bar = QStatusBar(self)
        status_bar.setSizeGripEnabled(False)
        self._status_label = QLabel("Ready. Load a catalogue or run a scan.", self)
        status_bar.addWidget(self._status_label, 1)
        self._provider_label = QLabel("", self)
        self._provider_label.setToolTip(
            "PlumbScout works without AI. An AI provider set as active in PlumbCenter shows here.")
        status_bar.addPermanentWidget(self._provider_label)
        self._version_label = QLabel(f"PlumbScout {__version__}", self)
        status_bar.addPermanentWidget(self._version_label)
        self.setStatusBar(status_bar)
        self.sync_plumbcenter_providers()
        self._on_page_changed(0)

    def _nav_button(self, parent: QWidget, text: str, icon_name: str, tooltip: str = "") -> QPushButton:
        button = QPushButton(text, parent)
        button.setProperty("navItem", True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if tooltip:
            button.setToolTip(tooltip)
        self._themed_icons.append((button, icon_name, False))
        return button

    def _build_sidebar(self, parent: QWidget) -> QFrame:
        sidebar = QFrame(parent)
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(theme.design.SIDEBAR_WIDTH)
        lay = QVBoxLayout(sidebar)
        lay.setContentsMargins(12, 16, 12, 12)
        lay.setSpacing(2)

        brand = QHBoxLayout()
        brand.setContentsMargins(4, 0, 0, 0)
        brand.setSpacing(10)
        mark = QLabel(sidebar)
        mark.setPixmap(theme.brand_pixmap(28))
        brand.addWidget(mark)
        names = QVBoxLayout()
        names.setSpacing(0)
        title = QLabel("PlumbScout", sidebar)
        title.setObjectName("brandTitle")
        subtitle = QLabel("Supplier price watch", sidebar)
        subtitle.setObjectName("brandSubtitle")
        names.addWidget(title)
        names.addWidget(subtitle)
        brand.addLayout(names, 1)
        lay.addLayout(brand)
        lay.addSpacing(20)

        section = QLabel("Workflow", sidebar)
        section.setProperty("role", "sectionLabel")
        lay.addWidget(section)
        lay.addSpacing(4)
        self.nav_buttons: List[QPushButton] = []
        for index, (label, _title, subtitle_text, icon_name) in enumerate(self.PAGES):
            button = self._nav_button(sidebar, label, icon_name, subtitle_text)
            button.clicked.connect(lambda _=False, i=index: self.tabs.setCurrentIndex(i))
            self.nav_buttons.append(button)
            lay.addWidget(button)
        lay.addStretch(1)

        self.btn_guide = self._nav_button(sidebar, "Guide", "info", "Guided tours of each page (?)")
        self.btn_guide.clicked.connect(self.open_guide)
        self.btn_commands = self._nav_button(sidebar, "Commands", "command", "Command palette (Ctrl+K)")
        self.btn_commands.clicked.connect(self.open_command_palette)
        self.btn_theme = self._nav_button(sidebar, "Light theme", "sun", "Switch between dark and light")
        self.btn_theme.clicked.connect(self.toggle_theme)
        for button in (self.btn_guide, self.btn_commands, self.btn_theme):
            lay.addWidget(button)
        return sidebar

    def _build_page_header(self, parent: QWidget) -> QFrame:
        header = QFrame(parent)
        header.setObjectName("pageHeader")
        lay = QHBoxLayout(header)
        lay.setContentsMargins(24, 14, 24, 14)
        lay.setSpacing(8)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.page_title = QLabel("", header)
        self.page_title.setProperty("role", "pageTitle")
        self.page_subtitle = QLabel("", header)
        self.page_subtitle.setProperty("role", "pageSubtitle")
        titles.addWidget(self.page_title)
        titles.addWidget(self.page_subtitle)
        lay.addLayout(titles, 1)
        self.btn_header_open = QPushButton("Open catalogue", header)
        self.btn_header_open.setToolTip("Open an HTML catalogue (Ctrl+O)")
        self._themed_icons.append((self.btn_header_open, "folder-open", False))
        self.btn_header_scan = QPushButton("Run scan", header)
        self.btn_header_scan.setProperty("variant", "primary")
        self.btn_header_scan.setToolTip("Scan the source and save a snapshot (Ctrl+R)")
        lay.addWidget(self.btn_header_open, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.btn_header_scan, 0, Qt.AlignmentFlag.AlignVCenter)
        return header

    def _on_page_changed(self, index: int) -> None:
        if not 0 <= index < len(self.PAGES):
            return
        _label, title, subtitle, _icon = self.PAGES[index]
        self.page_title.setText(title)
        self.page_subtitle.setText(subtitle)
        for i, button in enumerate(self.nav_buttons):
            button.setProperty("active", i == index)
            button.style().unpolish(button)
            button.style().polish(button)
        self._refresh_icons()

    def _refresh_icons(self) -> None:
        """Re-tint every Lucide icon for the current theme and page."""
        current = self.tabs.currentIndex() if hasattr(self, "tabs") else -1
        for widget, name, _active in self._themed_icons:
            active = widget in getattr(self, "nav_buttons", ()) and self.nav_buttons.index(widget) == current
            widget.setIcon(theme.icon(name, active))
        if hasattr(self, "btn_header_scan"):
            t = theme.current_tokens()
            self.btn_header_scan.setIcon(theme.pn.icon("play", t.text_on_accent))
        dark = theme.current_tokens().name == "dark"
        if hasattr(self, "btn_theme"):
            self.btn_theme.setText("Light theme" if dark else "Dark theme")
            self.btn_theme.setIcon(theme.icon("sun" if dark else "moon"))
        for panel in ("diff_panel", "history_panel", "scanner_panel"):
            refresh = getattr(getattr(self, panel, None), "refresh_theme", None)
            if refresh is not None:
                refresh()

    def _build_menus_and_toolbar(self) -> None:
        menu_bar = self.menuBar()

        # File menu
        file_menu = menu_bar.addMenu("&File")

        self.action_open_html = QAction("Open &HTML catalogue…", self)
        self.action_open_html.setShortcut(QKeySequence.StandardKey.Open)
        self.action_open_html.triggered.connect(self._on_open_html_dialog)
        file_menu.addAction(self.action_open_html)

        self.action_load_config = QAction("&Load config JSON…", self)
        self.action_load_config.triggered.connect(self._on_load_config_dialog)
        file_menu.addAction(self.action_load_config)

        self.action_save_config = QAction("&Save config JSON…", self)
        self.action_save_config.setShortcut(QKeySequence.StandardKey.Save)
        self.action_save_config.triggered.connect(self._on_save_config_dialog)
        file_menu.addAction(self.action_save_config)

        file_menu.addSeparator()

        self.action_load_demo = QAction("Load &Demo Fixture", self)
        self.action_load_demo.triggered.connect(self.load_demo_example)
        file_menu.addAction(self.action_load_demo)
        self.action_demo_compare = QAction("Run demo &comparison", self)
        self.action_demo_compare.triggered.connect(self.run_demo_comparison)
        file_menu.addAction(self.action_demo_compare)
        self.action_leave_demo = QAction("Leave demo", self)
        self.action_leave_demo.triggered.connect(self.leave_demo)
        file_menu.addAction(self.action_leave_demo)

        file_menu.addSeparator()

        self.action_quit = QAction("&Quit", self)
        self.action_quit.setShortcut(QKeySequence.StandardKey.Quit)
        self.action_quit.triggered.connect(self.close)
        file_menu.addAction(self.action_quit)

        # Edit menu
        edit_menu = menu_bar.addMenu("&Edit")

        self.action_undo_schema = QAction("&Undo schema edit", self)
        self.action_undo_schema.setShortcut(QKeySequence.StandardKey.Undo)
        self.action_undo_schema.triggered.connect(self.schema_mapper.undo)
        edit_menu.addAction(self.action_undo_schema)

        self.action_redo_schema = QAction("&Redo schema edit", self)
        self.action_redo_schema.setShortcut(QKeySequence.StandardKey.Redo)
        self.action_redo_schema.triggered.connect(self.schema_mapper.redo)
        edit_menu.addAction(self.action_redo_schema)

        edit_menu.addSeparator()

        self.action_template_gallery = QAction("Column layout &templates…", self)
        self.action_template_gallery.triggered.connect(self.open_template_gallery)
        edit_menu.addAction(self.action_template_gallery)

        # Actions menu
        actions_menu = menu_bar.addMenu("&Scan")

        self.action_run_scan = QAction("&Run scan && save snapshot", self)
        self.action_run_scan.setShortcut(QKeySequence("Ctrl+R"))
        self.action_run_scan.triggered.connect(self._on_toolbar_scan)
        actions_menu.addAction(self.action_run_scan)

        self.action_refresh_history = QAction("Refresh &history", self)
        self.action_refresh_history.setShortcut(QKeySequence("F5"))
        self.action_refresh_history.triggered.connect(self.history_panel.refresh_history)
        actions_menu.addAction(self.action_refresh_history)

        self.action_sync_providers = QAction("Sync &PlumbCenter providers", self)
        self.action_sync_providers.triggered.connect(self._on_sync_providers_clicked)
        actions_menu.addAction(self.action_sync_providers)

        # View menu
        view_menu = menu_bar.addMenu("&View")

        self.action_command_palette = QAction("&Command palette…", self)
        self.action_command_palette.setShortcut(QKeySequence("Ctrl+K"))
        self.action_command_palette.triggered.connect(self.open_command_palette)
        view_menu.addAction(self.action_command_palette)

        self.action_toggle_theme = QAction("Toggle &dark / light theme", self)
        self.action_toggle_theme.triggered.connect(self.toggle_theme)
        view_menu.addAction(self.action_toggle_theme)

        # Help menu
        help_menu = menu_bar.addMenu("&Help")
        self.action_guide = QAction("&Guide and tours", self)
        self.action_guide.setShortcuts([QKeySequence("?"), QKeySequence(Qt.Key.Key_F1)])
        self.action_guide.triggered.connect(self.open_guide)
        help_menu.addAction(self.action_guide)
        self.action_update_check = QAction("Check for &updates at startup", self)
        self.action_update_check.setCheckable(True)
        self.action_update_check.setChecked(self.update_check_enabled())
        self.action_update_check.toggled.connect(
            lambda on: self._settings.setValue(self.SETTING_UPDATE_CHECK, bool(on)))
        help_menu.addAction(self.action_update_check)
        help_menu.addSeparator()
        self.action_about = QAction("&About PlumbScout", self)
        self.action_about.triggered.connect(self._on_about)
        help_menu.addAction(self.action_about)

        self.btn_header_open.clicked.connect(self.action_open_html.trigger)
        self.btn_header_scan.clicked.connect(self.action_run_scan.trigger)

    def _connect_signals(self) -> None:
        self.schema_mapper.set_config_provider(self._build_merged_config)
        self.schema_mapper.configChanged.connect(self._on_schema_config_changed)
        self.schema_mapper.fullConfigLoaded.connect(self._apply_config_file)
        self.schema_mapper.demoRequested.connect(self.load_demo_example)
        self.schema_mapper.demoComparisonRequested.connect(self.run_demo_comparison)
        self.diff_panel.empty_state.action_clicked.connect(self.run_demo_comparison)
        self.scanner_panel.scanCompleted.connect(self._on_scan_completed)
        self.scanner_panel.scanFailed.connect(lambda message: self.set_status(f"Scan failed: {message}"))
        self.history_panel.compareRequested.connect(self._on_history_compare_requested)
        self.updateChecked.connect(self.set_status)

    def _init_live_sync(self) -> None:
        """Start watching ~/.plumbnote/providers.json and settings.json for live changes."""
        self.plumbnote_watcher = PlumbnoteSyncWatcher(
            providers_path=self._providers_path,
            settings_path=self._settings_path,
            parent=self,
        )
        self.plumbnote_watcher.providersUpdated.connect(self._on_providers_updated)
        self.plumbnote_watcher.themeUpdated.connect(self.apply_theme_mode)
        self.apply_theme_mode(load_theme_preference(self._settings_path))
        app = QApplication.instance()
        if app is not None:  # "system" follows the OS while the app runs
            theme.pn.watch_system_theme(
                app, lambda: self.apply_theme_mode("system") if self._theme_mode == "system" else None)

    def closeEvent(self, event) -> None:
        """Persist layout, stop watchers, and wait for any active scan thread before teardown."""
        self.save_ui_state()
        if hasattr(self, "plumbnote_watcher"):
            self.plumbnote_watcher.stop()
        self.hide()
        self.scanner_panel.set_auto_scan_enabled(False)
        if getattr(self, "_tray_icon", None) is not None:
            self._tray_icon.hide()
        self.scanner_panel.wait_for_active_scan()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Public / Testable Coordination Methods
    # ------------------------------------------------------------------
    def apply_config(self, config: PlumbScoutConfig) -> bool:
        """Propagate a PlumbScoutConfig to all panels. False when its alerts block is invalid."""
        self._config = config
        self.schema_mapper.set_config(config)
        self.scanner_panel.set_config(config)
        self.history_panel.set_config(config)
        self.history_panel.refresh_history()
        if self.history_panel.legacy_source is not None:
            self.set_status(f"Old snapshots found in {self.history_panel.legacy_source}: "
                            "see History to copy them, or the next scan starts a new baseline.")
        if "alerts" in config.extras:  # the same thresholds the CLI uses for this config
            try:
                self.diff_panel.set_alert_rules(AlertRules.from_dict(config.extras["alerts"]))
            except ConfigValidationError as exc:
                self.set_status(f"Config error: {exc}")
                return False
        self.set_status("Configuration applied.")
        return True

    def load_config_file(self, path: str | Path) -> PlumbScoutConfig:
        """Load configuration from a JSON file and apply it to all panels."""
        cfg = load_config(path)
        self._apply_config_file(cfg, str(path))
        return cfg

    def _apply_config_file(self, cfg: PlumbScoutConfig, path: str) -> None:
        if self._pre_demo is not None:  # the loaded config brings its own history folder
            self._pre_demo = None
            self.demo_banner.hide()
        self.history_panel.legacy_candidates = legacy_history_candidates(path)  # same search as the CLI
        if self.apply_config(cfg):
            self.set_status(f"Loaded configuration: {Path(path).name}")

    @staticmethod
    def demo_dir() -> Path:
        """The demo workspace: sample pages and a snapshot history of their own, never the user's."""
        return Path(tempfile.gettempdir()) / "plumbscout-demo"

    def is_demo_active(self) -> bool:
        return self._pre_demo is not None

    def _enter_demo(self) -> Path:
        from ..demo import DEMO_CONFIG  # imported on use: the demo is not on the startup path

        if self._pre_demo is None:  # keep the user's own setup, restored by leave_demo()
            try:
                own = self._build_merged_config()
            except Exception:  # noqa: BLE001 - a half-edited schema: keep the last applied config
                own = self._config
            self._pre_demo = (own, self.diff_panel.get_alert_rules())
        demo_dir = self.demo_dir()
        self.history_panel.legacy_candidates = []  # sample data: never offer to import old history
        self.apply_config(PlumbScoutConfig.from_dict({**DEMO_CONFIG, "history_dir": str(demo_dir / "history")}))
        self.demo_banner.show_message(
            "info", f"Demo workspace: sample data, saved apart from your own history (in {demo_dir}).",
            "Leave demo")
        return demo_dir

    def leave_demo(self) -> bool:
        """Close the demo workspace: the user's own config, history folder and alert rules come back."""
        if self._pre_demo is None:
            return False
        config, rules = self._pre_demo
        self._pre_demo = None
        self.demo_banner.hide()
        self.apply_config(config)
        self.diff_panel.set_alert_rules(rules)
        self.diff_panel.set_diff_result({})
        self.scanner_panel.set_source("")
        self.set_status(f"Left the demo. Snapshots are saved in {config.snapshot.history_dir} again.")
        return True

    def load_demo_example(self) -> None:
        """Load the demo catalogue and its config (generated from the package, so pip installs have it)."""
        from ..demo import LAST_WEEK, catalogue_html

        demo_dir = self._enter_demo()
        html = catalogue_html("Sample supplier price list (this week)", LAST_WEEK)
        demo_html = demo_dir / "supplier-price-list.html"
        try:
            demo_html.parent.mkdir(parents=True, exist_ok=True)
            demo_html.write_text(html, encoding="utf-8")
            self.scanner_panel.set_source(str(demo_html))
        except OSError:
            pass  # the preview below still works; only the scanner source stays empty
        self.schema_mapper.load_html_text(html)
        self.schema_mapper.run_preview()
        self.set_status("Loaded the demo catalogue (sample data). Run demo comparison shows next week's changes.")

    def run_demo_comparison(self) -> Optional[Dict[str, Any]]:
        """Scan this week's sample list, then next week's, and show the diff with its alerts.

        Next week has a price rise, a drop, a removed and a new product, so a first-time user sees
        what PlumbScout is for. Both scans go to the demo workspace's own history.
        """
        from ..demo import THIS_WEEK, catalogue_html
        from ..diff_service import run_scan_workflow

        self.load_demo_example()
        demo_dir = self.demo_dir()
        shutil.rmtree(demo_dir / "history", ignore_errors=True)  # every run starts from the same baseline
        next_week = demo_dir / "supplier-price-list-next-week.html"
        try:
            next_week.write_text(catalogue_html("Sample supplier price list (next week)", THIS_WEEK), encoding="utf-8")
            cfg = self._build_merged_config()
            run_scan_workflow(str(demo_dir / "supplier-price-list.html"), cfg)
            result = run_scan_workflow(str(next_week), cfg)
        except Exception as exc:  # noqa: BLE001 - shown to the user; the demo must not crash the app
            self.set_status(f"Demo comparison failed: {exc}")
            return None
        self.scanner_panel.set_source(str(next_week))
        self._on_scan_completed(result)
        counts = result["diff"].get("counts", {})
        alerts = self.diff_panel.current_alerts()
        self.set_status(
            f"Demo comparison: {counts.get('changed', 0)} changed, {counts.get('removed', 0)} removed, "
            f"{counts.get('added', 0)} added; {len(alerts)} alert(s). Leave demo returns to your own history.")
        return result

    def set_status(self, message: str) -> None:
        """Update the bottom status bar text."""
        self._status_label.setText(message)

    def sync_plumbcenter_providers(self, path: Optional[str | Path] = None) -> Dict[str, Any]:
        """Read shared PlumbCenter provider metadata and update the status bar indicator."""
        target = path if path is not None else self._providers_path
        try:
            summary = sync_provider_summary(target)
        except Exception:
            summary = {
                "path": str(target or ""),
                "found": False,
                "enabled_ids": [],
                "active": None,
                "label": NO_AI_LABEL,
            }
        self._on_providers_updated(summary)
        return summary

    def _on_providers_updated(self, summary: Dict[str, Any]) -> None:
        self._provider_summary = summary
        self._provider_label.setText(summary.get("label", NO_AI_LABEL))

    def apply_theme_mode(self, mode: str) -> str:
        """Apply 'dark', 'light', or 'system' theme to the active QApplication."""
        app = QApplication.instance()
        if app is not None:
            resolved = apply_theme(app, mode)
        else:
            resolved = "light" if (mode or "").strip().lower() == "light" else "dark"
        self._current_theme = resolved
        self._theme_mode = (mode or "dark").strip().lower()
        self._refresh_icons()
        return resolved

    def toggle_theme(self) -> str:
        """Switch between dark and light themes."""
        next_mode = "light" if self._current_theme == "dark" else "dark"
        resolved = self.apply_theme_mode(next_mode)
        self.set_status(f"Theme switched to {resolved}.")
        return resolved

    def save_ui_state(self) -> None:
        """Persist window geometry, dock/toolbar state, and panel splitters via QSettings."""
        self._settings.setValue("ui/windowGeometry", self.saveGeometry())
        self._settings.setValue("ui/windowState", self.saveState())
        if hasattr(self.schema_mapper, "main_splitter"):
            self._settings.setValue("ui/schemaSplitter", self.schema_mapper.main_splitter.saveState())
        if hasattr(self.history_panel, "main_splitter"):
            self._settings.setValue("ui/historySplitter", self.history_panel.main_splitter.saveState())
        self._settings.setValue("alerts/rules", json.dumps(self.diff_panel.get_alert_rules().to_dict()))
        self._settings.setValue("scheduler/minutes", int(self.scanner_panel.spin_auto_minutes.value()))
        self._settings.sync()

    def restore_ui_state(self) -> None:
        """Restore persisted window geometry, panel splitters, and alert rules from QSettings."""
        geom = self._settings.value("ui/windowGeometry")
        if isinstance(geom, QByteArray) and not geom.isEmpty():
            self.restoreGeometry(geom)
        state = self._settings.value("ui/windowState")
        if isinstance(state, QByteArray) and not state.isEmpty():
            self.restoreState(state)
        schema_split = self._settings.value("ui/schemaSplitter")
        if (
            isinstance(schema_split, QByteArray)
            and not schema_split.isEmpty()
            and hasattr(self.schema_mapper, "main_splitter")
        ):
            self.schema_mapper.main_splitter.restoreState(schema_split)
        hist_split = self._settings.value("ui/historySplitter")
        if (
            isinstance(hist_split, QByteArray)
            and not hist_split.isEmpty()
            and hasattr(self.history_panel, "main_splitter")
        ):
            self.history_panel.main_splitter.restoreState(hist_split)
        raw_rules = self._settings.value("alerts/rules")
        if isinstance(raw_rules, str) and raw_rules.strip():
            try:
                self.diff_panel.set_alert_rules(AlertRules.from_dict(json.loads(raw_rules)))
            except (json.JSONDecodeError, ValueError, TypeError, ConfigValidationError):
                pass
        raw_minutes = self._settings.value("scheduler/minutes")
        try:
            if raw_minutes is not None:
                self.scanner_panel.spin_auto_minutes.setValue(int(raw_minutes))
        except (TypeError, ValueError):
            pass

    def notify_scheduled_alerts(self, diff: Dict[str, Any]) -> int:
        """Raise a desktop notification when a scheduled scan trips alert rules.

        Returns the number of violations announced (0 when nothing fired).
        """
        alerts = self.diff_panel.current_alerts()
        if not alerts:
            return 0
        counts = diff.get("counts", {})
        title = f"PlumbScout: {len(alerts)} price alert(s)"
        body = (
            f"Changed {counts.get('changed', 0)}, removed {counts.get('removed', 0)}. "
            + "; ".join(a.message for a in alerts[:2])
        )
        if QSystemTrayIcon.isSystemTrayAvailable():
            if getattr(self, "_tray_icon", None) is None:
                self._tray_icon = QSystemTrayIcon(self.windowIcon(), self)
                self._tray_icon.setToolTip("PlumbScout")
            self._tray_icon.show()
            self._tray_icon.showMessage(title, body, QSystemTrayIcon.MessageIcon.Warning, 10000)
        QApplication.alert(self)
        self.set_status(f"{title} — {body}")
        return len(alerts)

    def open_template_gallery(self) -> None:
        """Open the column layout templates and switch to Schema Mapper."""
        self.tabs.setCurrentIndex(self.TAB_SCHEMA)
        dlg = self.schema_mapper.create_template_gallery()
        dlg.exec()

    def build_command_entries(self) -> List[CommandEntry]:
        """Build the list of commands exposed in the Ctrl+K Command palette."""
        return [
            CommandEntry("tab.schema", "Go to Schema Mapper", "Navigate", "", lambda: self.tabs.setCurrentIndex(self.TAB_SCHEMA)),
            CommandEntry("tab.scanner", "Go to Allowlist & Cache Scanner", "Navigate", "", lambda: self.tabs.setCurrentIndex(self.TAB_SCANNER)),
            CommandEntry("tab.diff", "Go to Price Diff Table", "Navigate", "", lambda: self.tabs.setCurrentIndex(self.TAB_DIFF)),
            CommandEntry("tab.history", "Go to Snapshot History & Export", "Navigate", "", lambda: self.tabs.setCurrentIndex(self.TAB_HISTORY)),
            CommandEntry("schema.templates", "Open Column Layout Templates...", "Schema", "", self.open_template_gallery),
            CommandEntry("schema.undo", "Undo Schema Edit", "Edit", "Ctrl+Z", self.schema_mapper.undo),
            CommandEntry("schema.redo", "Redo Schema Edit", "Edit", "Ctrl+Y", self.schema_mapper.redo),
            CommandEntry("file.demo", "Load Demo Catalogue Fixture", "File", "", self.load_demo_example),
            CommandEntry("file.demo_compare", "Run demo comparison (sample price changes)", "File", "",
                         self.run_demo_comparison),
            CommandEntry("file.leave_demo", "Leave demo", "File", "", self.leave_demo),
            CommandEntry("file.open_html", "Open HTML catalogue...", "File", "Ctrl+O", self._on_open_html_dialog),
            CommandEntry("scan.run", "Run scan & save snapshot", "Scan", "Ctrl+R", self._on_toolbar_scan),
            CommandEntry(
                "scan.auto",
                "Toggle Scheduled Auto-Scan",
                "Scan",
                "",
                lambda: self.scanner_panel.set_auto_scan_enabled(not self.scanner_panel.is_auto_scan_enabled()),
            ),
            CommandEntry("scan.dry_run", "Run Dry-run preview Scan", "Scan", "", lambda: self.scanner_panel.start_scan_async(save=False)),
            CommandEntry("history.refresh", "Refresh Snapshot History", "History", "F5", self.history_panel.refresh_history),
            CommandEntry("providers.sync", "Sync PlumbCenter Providers", "Sync", "", self._on_sync_providers_clicked),
            CommandEntry("help.guide", "Open the Guide and tours", "Help", "?", self.open_guide),
            CommandEntry("theme.toggle", "Toggle dark / light theme", "View", "", self.toggle_theme),
            CommandEntry("export.md", "Export Price Diff as Markdown...", "Export", "", lambda: self.diff_panel._export_dialog("md")),
            CommandEntry("export.html", "Export Price Diff as HTML Report...", "Export", "", lambda: self.diff_panel._export_dialog("html")),
        ]

    def create_command_palette(self) -> CommandPaletteDialog:
        """Instantiate the CommandPaletteDialog populated with current commands."""
        return CommandPaletteDialog(self.build_command_entries(), parent=self)

    def open_command_palette(self) -> None:
        """Show the modal Ctrl+K Command palette."""
        dlg = self.create_command_palette()
        dlg.exec()

    def _on_sync_providers_clicked(self) -> None:
        summary = self.sync_plumbcenter_providers()
        self.set_status(f"Synced {summary['label']} ({summary['path']})")

    # ------------------------------------------------------------------
    # Internal Slots
    # ------------------------------------------------------------------
    def _merged_dict(self, extraction_cfg: PlumbScoutConfig) -> Dict[str, Any]:
        """Extraction from ``extraction_cfg``, retrieval/snapshot from the Scanner tab, the rest kept."""
        settings = self.scanner_panel.get_retrieval_and_snapshot_settings()
        merged = config_to_dict(self._config)
        ext = config_to_dict(extraction_cfg)
        for key in ("schema", "required_fields", "price_fields", "unique_key_fields", "column_indexes",
                    "decimal_separator", "table_index"):
            merged[key] = ext[key]
        for key in ("allowlist", "max_redirects", "pacing_delay", "cache_dir", "history_dir"):
            if key in settings:
                merged[key] = settings[key]
        return merged

    def _build_merged_config(self) -> PlumbScoutConfig:
        """Merge extraction schema from SchemaMapper with retrieval/snapshot from ScannerPanel."""
        try:
            schema_cfg = self.schema_mapper.get_config()
        except Exception:
            schema_cfg = self._config
        self._config = PlumbScoutConfig.from_dict(self._merged_dict(schema_cfg))
        return self._config

    def _on_schema_config_changed(self, cfg: PlumbScoutConfig) -> None:
        # Merge ONLY extraction fields from cfg with live scanner retrieval/snapshot settings
        try:
            merged = PlumbScoutConfig.from_dict(self._merged_dict(cfg))
        except ConfigValidationError as exc:
            self.set_status(f"Config error: {exc}")
            return
        self._config = merged
        self.schema_mapper.set_base_config(merged)
        self.scanner_panel.set_extraction_config(merged.extraction)
        self.history_panel.set_config(merged)
        self.set_status(
            f"Schema updated ({len(merged.extraction.schema)} fields, "
            f"keys: {', '.join(sorted(merged.extraction.unique_key_fields))})."
        )

    def _on_scan_completed(self, result: Dict[str, Any]) -> None:
        diff = result.get("diff")
        if diff:
            self.diff_panel.price_fields = sorted(self._config.extraction.price_fields)
            self.diff_panel.set_diff_result(diff)
            counts = diff.get("counts", {})
            self.set_status(
                f"Scan complete — Added: {counts.get('added', 0)}, "
                f"Changed: {counts.get('changed', 0)}, "
                f"Removed: {counts.get('removed', 0)}."
            )
            if result.get("previous_snapshot_id") is None:
                # A first scan has nothing to compare with: say "baseline", not "Added: 10".
                products = len(result.get("records") or [])
                self.set_status(
                    f"Baseline saved: {products} products. The next scan is compared with it."
                    if result.get("saved") else f"Dry run: {products} products read; no snapshot to compare with yet."
                )
            else:
                self.tabs.setCurrentIndex(self.TAB_DIFF)
            if self.scanner_panel.last_scan_was_scheduled():
                self.notify_scheduled_alerts(diff)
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
        self.diff_panel.price_fields = sorted(self._config.extraction.price_fields)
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
            self, "Open HTML catalogue", "", "HTML Files (*.html *.htm);;All Files (*)"
        )
        if path:
            self.leave_demo()  # a real catalogue: back to the user's own history folder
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

    def open_guide_on_first_run(self) -> bool:
        """Open the Guide the first time the app starts for this user; later starts leave it closed."""
        stored = self._settings.value(self.SETTING_GUIDE_SHOWN, False)
        if stored is True or str(stored).lower() == "true":
            return False
        self._settings.setValue(self.SETTING_GUIDE_SHOWN, True)
        self.open_guide()
        return True

    def open_guide(self) -> GuideDialog:
        """Open (or bring back) the guided tours; a tour switches to the screen it explains."""
        dialog = getattr(self, "_guide", None)
        if dialog is None:
            dialog = self._guide = GuideDialog(self.tabs.setCurrentIndex, self)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog

    def update_check_enabled(self) -> bool:
        """Help > Check for updates at startup (default on) and not PLUMBSCOUT_NO_UPDATE_CHECK."""
        from .. import updater

        stored = self._settings.value(self.SETTING_UPDATE_CHECK, True)
        on = stored if isinstance(stored, bool) else str(stored).lower() not in ("false", "0")
        return on and not updater.disabled_by_env()

    def start_update_check(self, fetcher=None) -> Optional[threading.Thread]:
        """Check GitHub Releases on a daemon thread, so startup never waits; says nothing when offline."""
        from .. import updater

        if not self.update_check_enabled():
            return None

        def work() -> None:
            try:
                result = updater.check(fetcher)
            except Exception:  # noqa: BLE001 - offline or rate-limited: stay quiet
                return
            if result.update_available:
                try:
                    self.updateChecked.emit(result.message())
                except RuntimeError:  # the window was closed while the check ran
                    pass

        thread = threading.Thread(target=work, name="plumbscout-update-check", daemon=True)
        thread.start()
        return thread

    def _on_about(self) -> None:
        QMessageBox.about(
            self,
            "About PlumbScout",
            f"<b>PlumbScout {__version__}</b><br>"
            "Native Qt 6 desktop application for structured HTML table extraction, "
            "permitted catalogue scanning, and supplier price change detection.<br><br>"
            "Built by Plumbnote (MIT License).",
        )
