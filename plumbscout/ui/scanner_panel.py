"""Allowlisted catalogue scanner panel with cache and snapshot workflow."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import ConfigValidationError, PlumbScoutConfig, create_default_config
from ..diff_service import run_scan_workflow
from ..retrieval import Retriever


class ScannerPanelWidget(QWidget):
    """Configure retrieval settings, run scans, and stream activity to a log."""

    scanCompleted = Signal(dict)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._config: PlumbScoutConfig = create_default_config()
        self._build_ui()
        self.set_config(self._config)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        src_row = QHBoxLayout()
        self.source_edit = QLineEdit(self)
        self.source_edit.setPlaceholderText("Local HTML path or https://allowed.example.com/…")
        self.btn_browse_html = QPushButton("Browse HTML", self)
        src_row.addWidget(QLabel("Source path/URL:", self))
        src_row.addWidget(self.source_edit, 1)
        src_row.addWidget(self.btn_browse_html)
        root.addLayout(src_row)

        allow_row = QHBoxLayout()
        self.allowlist = QListWidget(self)
        self.allowlist.setMaximumHeight(100)
        allow_btns = QVBoxLayout()
        self.btn_add_domain = QPushButton("Add Domain", self)
        self.btn_remove_domain = QPushButton("Remove Domain", self)
        allow_btns.addWidget(self.btn_add_domain)
        allow_btns.addWidget(self.btn_remove_domain)
        allow_btns.addStretch(1)
        allow_row.addWidget(QLabel("Allowlist:", self))
        allow_row.addWidget(self.allowlist, 1)
        allow_row.addLayout(allow_btns)
        root.addLayout(allow_row)

        opts_row = QHBoxLayout()
        self.spin_max_redirects = QSpinBox(self)
        self.spin_max_redirects.setRange(0, 50)
        self.spin_pacing = QDoubleSpinBox(self)
        self.spin_pacing.setRange(0.0, 3600.0)
        self.spin_pacing.setDecimals(2)
        self.spin_pacing.setSingleStep(0.25)
        opts_row.addWidget(QLabel("Max Redirects:", self))
        opts_row.addWidget(self.spin_max_redirects)
        opts_row.addSpacing(16)
        opts_row.addWidget(QLabel("Pacing Delay (s):", self))
        opts_row.addWidget(self.spin_pacing)
        opts_row.addStretch(1)
        root.addLayout(opts_row)

        dir_row = QHBoxLayout()
        self.cache_edit = QLineEdit(self)
        self.history_edit = QLineEdit(self)
        self.btn_pick_cache = QPushButton("Cache Dir…", self)
        self.btn_pick_history = QPushButton("History Dir…", self)
        dir_row.addWidget(QLabel("Cache Dir:", self))
        dir_row.addWidget(self.cache_edit, 1)
        dir_row.addWidget(self.btn_pick_cache)
        dir_row.addSpacing(12)
        dir_row.addWidget(QLabel("History Dir:", self))
        dir_row.addWidget(self.history_edit, 1)
        dir_row.addWidget(self.btn_pick_history)
        root.addLayout(dir_row)

        flags_row = QHBoxLayout()
        self.chk_offline = QCheckBox("Offline Mode", self)
        self.chk_refresh = QCheckBox("Refresh (bypass cache)", self)
        flags_row.addWidget(self.chk_offline)
        flags_row.addWidget(self.chk_refresh)
        flags_row.addStretch(1)
        root.addLayout(flags_row)

        action_row = QHBoxLayout()
        self.btn_scan_save = QPushButton("Scan & Save Snapshot", self)
        self.btn_dry_run = QPushButton("Dry-Run Preview", self)
        self.btn_clear_cache = QPushButton("Clear Cache", self)
        action_row.addWidget(self.btn_scan_save)
        action_row.addWidget(self.btn_dry_run)
        action_row.addWidget(self.btn_clear_cache)
        action_row.addStretch(1)
        root.addLayout(action_row)

        self.log = QPlainTextEdit(self)
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(160)
        root.addWidget(QLabel("Activity Log", self))
        root.addWidget(self.log, 1)

        self.btn_browse_html.clicked.connect(self._on_browse_html)
        self.btn_add_domain.clicked.connect(self._on_add_domain)
        self.btn_remove_domain.clicked.connect(self._on_remove_domain)
        self.btn_pick_cache.clicked.connect(self._on_pick_cache)
        self.btn_pick_history.clicked.connect(self._on_pick_history)
        self.btn_scan_save.clicked.connect(lambda: self.trigger_scan(save=True))
        self.btn_dry_run.clicked.connect(lambda: self.trigger_scan(save=False))
        self.btn_clear_cache.clicked.connect(self.clear_cache)

    def set_config(self, cfg: PlumbScoutConfig) -> None:
        """Populate controls from a PlumbScoutConfig."""
        self._config = cfg
        self.allowlist.clear()
        for domain in sorted(cfg.retrieval.allowlist):
            self.allowlist.addItem(domain)
        self.spin_max_redirects.setValue(cfg.retrieval.max_redirects)
        self.spin_pacing.setValue(float(cfg.retrieval.pacing_delay))
        self.cache_edit.setText(str(cfg.retrieval.cache_dir or ""))
        self.history_edit.setText(str(cfg.snapshot.history_dir))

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
            "refresh": self.chk_refresh.isChecked(),
        }

    def set_source(self, source: str) -> None:
        """Set scan source path or URL without opening dialogs."""
        self.source_edit.setText(source)

    def trigger_scan(self, save: bool = True) -> Optional[Dict[str, Any]]:
        """Run the scan workflow; emit scanCompleted when a result is produced."""
        source = self.source_edit.text().strip()
        if not source:
            self._log("Scan aborted: no source path or URL.")
            return None

        settings = self.get_retrieval_and_snapshot_settings()
        flat = {
            "schema": dict(self._config.extraction.schema),
            "required_fields": sorted(self._config.extraction.required_fields),
            "price_fields": sorted(self._config.extraction.price_fields),
            "unique_key_fields": sorted(self._config.extraction.unique_key_fields),
            "column_indexes": dict(self._config.extraction.column_indexes),
            "allowlist": settings["allowlist"],
            "max_redirects": settings["max_redirects"],
            "pacing_delay": settings["pacing_delay"],
            "cache_dir": settings["cache_dir"],
            "history_dir": settings["history_dir"],
            "export_formats": sorted(self._config.snapshot.export_formats),
            "deterministic_reporting": self._config.snapshot.deterministic_reporting,
        }

        try:
            cfg = PlumbScoutConfig.from_dict(flat)
        except ConfigValidationError as exc:
            self._log(f"Scan aborted: {exc}")
            return None

        self._config = cfg
        mode = "save snapshot" if save else "dry-run"
        self._log(f"Starting scan ({mode}): {source}")

        try:
            result = run_scan_workflow(
                source,
                cfg,
                offline=settings["offline"],
                refresh=settings["refresh"],
                save=save,
            )
        except Exception as exc:  # noqa: BLE001 — surface workflow errors in log
            self._log(f"Scan failed: {exc}")
            return None

        if result is None:
            self._log("Scan failed: workflow returned no result.")
            return None

        diff = result.get("diff") or {}
        counts = diff.get("counts", {})
        self._log(
            f"Scan finished — added={counts.get('added', 0)}, "
            f"changed={counts.get('changed', 0)}, "
            f"removed={counts.get('removed', 0)}"
            + (f", snapshot={result.get('snapshot_id')}" if result.get("saved") else "")
        )
        self.scanCompleted.emit(result)
        return result

    def clear_cache(self) -> None:
        """Clear the retrieval disk cache for the current cache directory."""
        settings = self.get_retrieval_and_snapshot_settings()
        cache_dir = settings.get("cache_dir") or ""
        flat = {
            "schema": dict(self._config.extraction.schema),
            "required_fields": sorted(self._config.extraction.required_fields),
            "price_fields": sorted(self._config.extraction.price_fields),
            "unique_key_fields": sorted(self._config.extraction.unique_key_fields),
            "column_indexes": dict(self._config.extraction.column_indexes),
            "allowlist": settings["allowlist"],
            "max_redirects": settings["max_redirects"],
            "pacing_delay": settings["pacing_delay"],
            "cache_dir": cache_dir,
            "history_dir": settings["history_dir"],
            "export_formats": sorted(self._config.snapshot.export_formats),
            "deterministic_reporting": self._config.snapshot.deterministic_reporting,
        }
        try:
            cfg = PlumbScoutConfig.from_dict(flat)
            Retriever(cfg.retrieval).clear_cache()
            self._log("Cache cleared.")
        except (ConfigValidationError, OSError) as exc:
            self._log(f"Clear cache failed: {exc}")

    def _log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log.appendPlainText(f"[{stamp}] {message}")

    def _on_browse_html(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select HTML Catalogue", "", "HTML Files (*.html *.htm);;All Files (*)"
        )
        if path:
            self.set_source(path)

    def _on_add_domain(self) -> None:
        domain, ok = QInputDialog.getText(self, "Add Allowlist Domain", "Domain:")
        if ok and domain.strip():
            self.allowlist.addItem(domain.strip())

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