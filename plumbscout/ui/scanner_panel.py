"""Allowlisted catalogue scanner panel with background worker thread, cache, and snapshot workflow."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from PySide6.QtCore import QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import (
    ConfigValidationError,
    ExtractionConfig,
    PlumbScoutConfig,
    config_to_dict,
    create_default_config,
    normalize_host,
)
from ..diff_service import run_scan_workflow
from ..retrieval import Retriever
from plumbnote_common.qt.widgets import Banner, Spinner

from . import theme


class _ScanWorker(QThread):
    """Runs run_scan_workflow off the GUI thread so network I/O never freezes the UI."""

    finishedResult = Signal(object)
    failedError = Signal(str)

    def __init__(
        self,
        source: str,
        config: PlumbScoutConfig,
        *,
        offline: bool,
        refresh: bool,
        save: bool,
        allow_mass_removal: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._source = source
        self._config = config
        self._offline = offline
        self._refresh = refresh
        self._save = save
        self._allow_mass_removal = allow_mass_removal

    def run(self) -> None:
        try:
            result = run_scan_workflow(
                self._source,
                self._config,
                offline=self._offline,
                refresh=self._refresh,
                save=self._save,
                allow_mass_removal=self._allow_mass_removal,
            )
            self.finishedResult.emit(result)
        except Exception as exc:  # noqa: BLE001 — surface workflow errors to UI thread
            self.failedError.emit(str(exc))


class ScannerPanelWidget(QWidget):
    """Configure retrieval settings, run scans off the GUI thread, and stream activity to a log."""

    scanCompleted = Signal(dict)
    scanFailed = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._config: PlumbScoutConfig = create_default_config()
        self._active_worker: Optional[_ScanWorker] = None
        self._last_result: Optional[Dict[str, Any]] = None
        self._last_scan_was_scheduled = False
        self.auto_scan_timer = QTimer(self)
        self.auto_scan_timer.timeout.connect(self._on_auto_scan_tick)
        self._last_save = True  # what Retry repeats
        self._build_ui()
        self.set_config(self._config)

    @staticmethod
    def _card(parent: QWidget, title: str) -> tuple:
        card = QFrame(parent)
        card.setProperty("panel", True)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 12, 16, 16)
        lay.setSpacing(10)
        heading = QLabel(title, card)
        heading.setProperty("role", "sectionTitle")
        lay.addWidget(heading)
        form = QFormLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(form.labelAlignment())
        lay.addLayout(form)
        return card, form

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(12)

        self.error_banner = Banner("danger", "", "Retry", self)
        self.error_banner.hide()
        self.error_banner.action_clicked.connect(lambda: self.start_scan_async(save=self._last_save))
        root.addWidget(self.error_banner)

        source_card, source_form = self._card(self, "Source")
        src_row = QHBoxLayout()
        self.source_edit = QLineEdit(self)
        self.source_edit.setPlaceholderText("Local HTML path or https://allowed.example.com/…")
        self.btn_browse_html = QPushButton("Browse…", self)
        src_row.addWidget(self.source_edit, 1)
        src_row.addWidget(self.btn_browse_html)
        source_form.addRow("Catalogue", src_row)

        allow_row = QHBoxLayout()
        self.allowlist = QListWidget(self)
        self.allowlist.setMaximumHeight(88)
        allow_btns = QVBoxLayout()
        self.btn_add_domain = QPushButton("Add domain", self)
        self.btn_remove_domain = QPushButton("Remove domain", self)
        self.btn_remove_domain.setProperty("variant", "ghost")
        allow_btns.addWidget(self.btn_add_domain)
        allow_btns.addWidget(self.btn_remove_domain)
        allow_btns.addStretch(1)
        # An empty allowlist blocks every website; say so instead of showing a blank box.
        self.allowlist_hint = QLabel(
            "Empty: no website can be fetched. Local HTML files always work. "
            "Add a supplier's domain to scan its page by URL.", self)
        self.allowlist_hint.setProperty("role", "muted")
        self.allowlist_hint.setWordWrap(True)
        allow_col = QVBoxLayout()
        allow_col.addWidget(self.allowlist, 1)
        allow_col.addWidget(self.allowlist_hint)
        model = self.allowlist.model()
        for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset):
            signal.connect(self._update_allowlist_hint)
        allow_row.addLayout(allow_col, 1)
        allow_row.addLayout(allow_btns)
        source_form.addRow("Allowed domains", allow_row)
        root.addWidget(source_card)

        options_card, options_form = self._card(self, "Options")
        opts_row = QHBoxLayout()
        self.spin_max_redirects = QSpinBox(self)
        self.spin_max_redirects.setRange(0, 20)
        self.spin_pacing = QDoubleSpinBox(self)
        self.spin_pacing.setRange(0.0, 3600.0)
        self.spin_pacing.setDecimals(2)
        self.spin_pacing.setSingleStep(0.25)
        opts_row.addWidget(self.spin_max_redirects)
        opts_row.addSpacing(24)
        opts_row.addWidget(QLabel("Pacing delay (s)", self))
        opts_row.addSpacing(8)
        opts_row.addWidget(self.spin_pacing)
        opts_row.addStretch(1)
        options_form.addRow("Max redirects", opts_row)

        self.cache_edit = QLineEdit(self)
        self.history_edit = QLineEdit(self)
        self.btn_pick_cache = QPushButton("Choose…", self)
        self.btn_pick_history = QPushButton("Choose…", self)
        for edit, button, label in ((self.cache_edit, self.btn_pick_cache, "Cache folder"),
                                    (self.history_edit, self.btn_pick_history, "History folder")):
            row = QHBoxLayout()
            row.addWidget(edit, 1)
            row.addWidget(button)
            options_form.addRow(label, row)

        for widget, name in (
            (self.source_edit, "Source path or URL"),
            (self.allowlist, "Allowlisted domains"),
            (self.spin_max_redirects, "Maximum redirects"),
            (self.spin_pacing, "Pacing delay in seconds"),
            (self.cache_edit, "Cache folder"),
            (self.history_edit, "History folder"),
        ):
            widget.setAccessibleName(name)

        flags_row = QHBoxLayout()
        # Scans always fetch the live page; the disk cache only serves Offline mode.
        self.chk_offline = QCheckBox("Offline mode (use cached copy)", self)
        flags_row.addWidget(self.chk_offline)
        self.chk_allow_mass_removal = QCheckBox("Accept mass removal", self)
        self.chk_allow_mass_removal.setToolTip(
            "A scan that loses more than half of the known products is rejected as a broken page.\n"
            "Tick this once if the supplier really did remove them; it unticks after the next scan."
        )
        flags_row.setSpacing(16)
        flags_row.addWidget(self.chk_allow_mass_removal)
        flags_row.addSpacing(24)
        self.chk_auto_scan = QCheckBox("Auto-scan every", self)
        self.chk_auto_scan.setToolTip("Re-scan the source on a schedule and save a snapshot each time")
        self.spin_auto_minutes = QSpinBox(self)
        self.spin_auto_minutes.setRange(1, 7 * 24 * 60)
        self.spin_auto_minutes.setValue(60)
        self.spin_auto_minutes.setSuffix(" min")
        self.auto_scan_status = QLabel("", self)
        flags_row.addWidget(self.chk_auto_scan)
        flags_row.addWidget(self.spin_auto_minutes)
        flags_row.addWidget(self.auto_scan_status)
        flags_row.addStretch(1)
        options_form.addRow("", flags_row)
        root.addWidget(options_card)

        action_row = QHBoxLayout()
        self.btn_scan_save = QPushButton("Scan && save snapshot", self)
        self.btn_scan_save.setProperty("variant", "primary")
        self.btn_dry_run = QPushButton("Dry-run preview", self)
        self.btn_clear_cache = QPushButton("Clear cache", self)
        self.btn_clear_cache.setProperty("variant", "danger")
        self.spinner = Spinner(theme.current_tokens().text_muted, 14, self)
        action_row.addWidget(self.btn_scan_save)
        action_row.addWidget(self.btn_dry_run)
        action_row.addWidget(self.spinner)
        action_row.addStretch(1)
        action_row.addWidget(self.btn_clear_cache)
        root.addLayout(action_row)

        log_title = QLabel("Activity log", self)
        log_title.setProperty("role", "sectionTitle")
        self.log = QPlainTextEdit(self)
        self.log.setObjectName("logOutput")
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(120)
        root.addWidget(log_title)
        root.addWidget(self.log, 1)

        self.btn_browse_html.clicked.connect(self._on_browse_html)
        self.btn_add_domain.clicked.connect(self._on_add_domain)
        self.btn_remove_domain.clicked.connect(self._on_remove_domain)
        self.btn_pick_cache.clicked.connect(self._on_pick_cache)
        self.btn_pick_history.clicked.connect(self._on_pick_history)
        self.btn_scan_save.clicked.connect(lambda: self.start_scan_async(save=True))
        self.btn_dry_run.clicked.connect(lambda: self.start_scan_async(save=False))
        self.btn_clear_cache.clicked.connect(self._on_clear_cache_clicked)
        self.chk_auto_scan.toggled.connect(self.set_auto_scan_enabled)
        self.spin_auto_minutes.valueChanged.connect(self._on_auto_minutes_changed)

    # ------------------------------------------------------------------
    # Scheduled auto-scan
    # ------------------------------------------------------------------
    def set_auto_scan_enabled(self, enabled: bool) -> None:
        """Start or stop the recurring auto-scan timer."""
        if self.chk_auto_scan.isChecked() != enabled:
            self.chk_auto_scan.setChecked(enabled)  # re-enters via toggled
            return
        if enabled:
            self.auto_scan_timer.start(self.auto_scan_interval_ms())
            self.auto_scan_status.setText(f"(next in {self.spin_auto_minutes.value()} min)")
            self._log(f"Auto-scan enabled: every {self.spin_auto_minutes.value()} min.")
        else:
            was_active = self.auto_scan_timer.isActive()
            self.auto_scan_timer.stop()
            self.auto_scan_status.setText("")
            if was_active:
                self._log("Auto-scan disabled.")

    def is_auto_scan_enabled(self) -> bool:
        return self.auto_scan_timer.isActive()

    def auto_scan_interval_ms(self) -> int:
        return int(self.spin_auto_minutes.value()) * 60 * 1000

    def last_scan_was_scheduled(self) -> bool:
        """True when the most recent completed scan was started by the auto-scan timer."""
        return self._last_scan_was_scheduled

    def _on_auto_minutes_changed(self, _value: int) -> None:
        if self.auto_scan_timer.isActive():
            self.auto_scan_timer.start(self.auto_scan_interval_ms())
            self.auto_scan_status.setText(f"(next in {self.spin_auto_minutes.value()} min)")

    def _on_auto_scan_tick(self) -> None:
        if self.is_scanning():
            self._log("Auto-scan skipped: previous scan still running.")
            return
        stamp = datetime.now().strftime("%H:%M")
        self.auto_scan_status.setText(f"(last run {stamp}, every {self.spin_auto_minutes.value()} min)")
        # A scheduled scan must read the live page, never the disk cache.
        if self.start_scan_async(save=True):
            self._last_scan_was_scheduled = True

    def set_config(self, cfg: PlumbScoutConfig) -> None:
        """Populate all controls from a PlumbScoutConfig."""
        self._config = cfg
        self.allowlist.clear()
        for domain in sorted(cfg.retrieval.allowlist):
            self.allowlist.addItem(domain)
        self.spin_max_redirects.setValue(cfg.retrieval.max_redirects)
        self.spin_pacing.setValue(float(cfg.retrieval.pacing_delay))
        self.cache_edit.setText(str(cfg.retrieval.cache_dir or ""))
        self.history_edit.setText(str(cfg.snapshot.history_dir))

    def set_extraction_config(self, extraction: ExtractionConfig) -> None:
        """Update only extraction config without touching live scanner UI fields."""
        self._config = PlumbScoutConfig(
            extraction=extraction,
            retrieval=self._config.retrieval,
            snapshot=self._config.snapshot,
        )

    def get_retrieval_and_snapshot_settings(self) -> Dict[str, Any]:
        """Return flat retrieval/snapshot settings from the current form state."""
        allowlist = sorted(
            self.allowlist.item(i).text()
            for i in range(self.allowlist.count())
            if self.allowlist.item(i).text().strip()
        )
        return {
            "allowlist": allowlist,
            "max_redirects": self.spin_max_redirects.value(),
            "pacing_delay": self.spin_pacing.value(),
            "cache_dir": self.cache_edit.text().strip(),
            "history_dir": self.history_edit.text().strip(),
            "offline": self.chk_offline.isChecked(),
        }

    def _config_with(self, settings: Dict[str, Any]) -> PlumbScoutConfig:
        """The current config with this tab's retrieval and history settings applied."""
        flat = config_to_dict(self._config)
        for key in ("allowlist", "max_redirects", "pacing_delay", "cache_dir", "history_dir"):
            flat[key] = settings[key]
        return PlumbScoutConfig.from_dict(flat)

    def set_source(self, source: str) -> None:
        """Set scan source path or URL without opening dialogs."""
        self.source_edit.setText(source)

    def _set_scanning_state(self, scanning: bool) -> None:
        self.btn_scan_save.setEnabled(not scanning)
        self.btn_dry_run.setEnabled(not scanning)
        if scanning:
            self.error_banner.hide()
            self.spinner.start()
        else:
            self.spinner.stop()

    def refresh_theme(self) -> None:
        """Re-tint the spinner for the current theme."""
        self.spinner.set_icon_color(theme.current_tokens().text_muted)

    def start_scan_async(self, save: bool = True) -> bool:
        """Start the scan workflow on a background QThread; returns True if launched."""
        if self._active_worker is not None and self._active_worker.isRunning():
            self._log("Scan already in progress.")
            return False

        source = self.source_edit.text().strip()
        if not source:
            self._log("Scan aborted: no source path or URL.")
            return False

        settings = self.get_retrieval_and_snapshot_settings()
        try:
            cfg = self._config_with(settings)
        except ConfigValidationError as exc:
            self._log(f"Scan aborted: {exc}")
            return False

        self._config = cfg
        self._last_result = None
        self._last_scan_was_scheduled = False
        self._last_save = save
        mode ="save snapshot" if save else "dry-run"
        self._log(f"Starting scan ({mode}): {source}")
        self._set_scanning_state(True)

        worker = _ScanWorker(
            source,
            cfg,
            offline=settings["offline"],
            refresh=not settings["offline"],  # a manual scan must not save stale cached content
            save=save,
            allow_mass_removal=self.chk_allow_mass_removal.isChecked(),
            parent=None,
        )
        self.chk_allow_mass_removal.setChecked(False)  # one scan only: it switches a safety check off
        worker.finishedResult.connect(self._on_worker_finished)
        worker.failedError.connect(self._on_worker_failed)
        worker.finished.connect(self._on_worker_cleanup)
        self._active_worker = worker
        worker.start()
        return True

    def is_scanning(self) -> bool:
        """Return True if a background scan worker is currently running."""
        return self._active_worker is not None and self._active_worker.isRunning()

    def wait_for_active_scan(self) -> None:
        """Disconnect UI slots and wait cleanly for any running scan worker before shutdown."""
        worker = self._active_worker
        if worker is None:
            return
        for sig, slot in (
            (worker.finishedResult, self._on_worker_finished),
            (worker.failedError, self._on_worker_failed),
            (worker.finished, self._on_worker_cleanup),
        ):
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        worker.wait()
        self._active_worker = None

    def trigger_scan(self, save: bool = True, wait: bool = True) -> Optional[Dict[str, Any]]:
        """Launch a scan on the background worker; if wait=True, wait without a nested event loop."""
        if not self.start_scan_async(save=save):
            return None
        if not wait:
            return None

        worker = self._active_worker
        if worker is not None:
            worker.wait()
            app = QApplication.instance()
            if app is not None:
                app.processEvents()
        return self._last_result

    def _on_worker_finished(self, result: Any) -> None:
        self._set_scanning_state(False)
        if result is None:
            self._log("Scan failed: workflow returned no result.")
            self._last_result = None
            return
        self._last_result = result
        diff = result.get("diff") or {}
        counts = diff.get("counts", {})
        for warning in result.get("warnings") or []:
            self._log(f"Warning: {warning}")
        if result.get("from_cache"):
            self._log("Used the cached copy of this page; untick Offline mode to fetch it again.")
        if result.get("previous_snapshot_id") is None:
            # Nothing to compare with yet: not "10 added", a baseline (as the CLI says).
            self._log(
                f"Scan finished — first snapshot, {len(result.get('records') or [])} products"
                + (f" saved as the baseline, snapshot={result.get('snapshot_id')}" if result.get("saved") else "")
            )
        else:
            self._log(
                f"Scan finished — added={counts.get('added', 0)}, "
                f"changed={counts.get('changed', 0)}, "
                f"removed={counts.get('removed', 0)}"
                + (", no changes, nothing new saved" if result.get("unchanged") else "")
                + (f", snapshot={result.get('snapshot_id')}" if result.get("saved") and not result.get("unchanged") else "")
            )
        self.scanCompleted.emit(result)

    def _on_worker_failed(self, error_message: str) -> None:
        self._set_scanning_state(False)
        self._last_result = None
        self._log(f"Scan failed: {error_message}")
        self.error_banner.show_message("danger", f"Scan failed: {error_message}", "Retry")
        self.scanFailed.emit(error_message)

    def _on_worker_cleanup(self) -> None:
        self._set_scanning_state(False)
        worker = self._active_worker
        if worker is not None and worker.isFinished():
            self._active_worker = None

    def clear_cache(self) -> int:
        """Remove only PlumbScout SHA-256 cache entries in cache_dir (no confirmation dialog)."""
        settings = self.get_retrieval_and_snapshot_settings()
        cache_dir = settings.get("cache_dir") or ""
        if not cache_dir:
            self._log("Clear cache skipped: no cache directory configured.")
            return 0
        try:
            cfg = self._config_with(settings)
            removed = Retriever(cfg.retrieval).clear_cache()
            self._log(f"Cache cleared ({removed} cache file(s) removed from {cache_dir}).")
            return removed
        except (ConfigValidationError, OSError) as exc:
            self._log(f"Clear cache failed: {exc}")
            return 0

    def _on_clear_cache_clicked(self) -> None:
        cache_dir = self.cache_edit.text().strip()
        if not cache_dir:
            self._log("Clear cache skipped: no cache directory configured.")
            return
        answer = QMessageBox.question(
            self,
            "Confirm Clear cache",
            f"Remove PlumbScout cache entries (*.json SHA-256 cache files) from:\n\n{cache_dir}\n\n"
            "Unrelated files in this folder will not be deleted.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.clear_cache()

    def _log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log.appendPlainText(f"[{stamp}] {message}")

    def _on_browse_html(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select HTML Catalogue", "", "HTML Files (*.html *.htm);;All Files (*)"
        )
        if path:
            self.set_source(path)

    def add_domain(self, text: str) -> Optional[str]:
        """Add a domain typed or pasted by the user (a URL is fine); returns the stored host or None."""
        host = normalize_host(text)
        if not host:
            self._log(f"Not a domain name: {text.strip()!r}")
            return None
        existing = {self.allowlist.item(i).text() for i in range(self.allowlist.count())}
        if host not in existing:
            self.allowlist.addItem(host)
        return host

    def _update_allowlist_hint(self, *_args) -> None:
        self.allowlist_hint.setVisible(self.allowlist.count() == 0)

    def _on_add_domain(self) -> None:
        domain, ok = QInputDialog.getText(self, "Add Allowlist Domain", "Domain (e.g. supplier.example.com):")
        if ok and domain.strip():
            self.add_domain(domain)

    def _on_remove_domain(self) -> None:
        row = self.allowlist.currentRow()
        if row >= 0:
            self.allowlist.takeItem(row)

    def _on_pick_cache(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select Cache Directory")
        if path:
            self.cache_edit.setText(path)

    def _on_pick_history(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select History Directory")
        if path:
            self.history_edit.setText(path)
