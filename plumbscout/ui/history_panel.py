"""Snapshot history browser with inspection, compare, and export."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import PlumbScoutConfig, config_to_dict, create_default_config, legacy_history_candidates
from ..diff_service import compare_snapshots_by_id
from ..snapshot import SnapshotHistory, copy_history, find_legacy_history
from plumbnote_common.qt.widgets import EmptyState

from . import theme
from .diff_panel import format_cell


class HistoryPanelWidget(QWidget):
    """List snapshots, inspect records, compare two selections, and export history."""

    compareRequested = Signal(dict)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._config: PlumbScoutConfig = create_default_config()
        self._history_dir = self._config.snapshot.history_dir
        # Where a version before 1.2.0 kept the history; the main window updates it per loaded config file.
        self.legacy_candidates: List[Path] = legacy_history_candidates()
        self.legacy_source: Optional[Path] = None
        self._build_ui()
        self.refresh_history()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        toolbar = QHBoxLayout()
        self.btn_refresh = QPushButton("Refresh", self)
        self.btn_compare = QPushButton("Compare selected", self)
        self.btn_compare.setProperty("variant", "primary")
        self.btn_export_json = QPushButton("Export JSON", self)
        self.btn_export_csv = QPushButton("Export CSV", self)
        toolbar.addWidget(self.btn_refresh)
        toolbar.addWidget(self.btn_compare)
        toolbar.addStretch(1)
        toolbar.addWidget(self.btn_export_json)
        toolbar.addWidget(self.btn_export_csv)
        root.addLayout(toolbar)

        # Shown only when the current history folder is empty but an older version left snapshots elsewhere.
        self.legacy_notice = QFrame(self)
        self.legacy_notice.setProperty("banner", True)
        self.legacy_notice.setProperty("tone", "info")
        notice_row = QHBoxLayout(self.legacy_notice)
        notice_row.setContentsMargins(12, 8, 8, 8)
        self.legacy_label = QLabel(self.legacy_notice)
        self.legacy_label.setWordWrap(True)
        self.legacy_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.btn_copy_legacy = QPushButton("Copy old history here", self.legacy_notice)
        self.btn_copy_legacy.setProperty("size", "sm")
        self.btn_copy_legacy.setToolTip("Copies the old snapshots; the old folder is not changed")
        notice_row.addWidget(self.legacy_label, 1)
        notice_row.addWidget(self.btn_copy_legacy)
        self.legacy_notice.setVisible(False)
        root.addWidget(self.legacy_notice)

        self.main_splitter = QSplitter(Qt.Orientation.Vertical, self)

        snaps_pane = QWidget(self.main_splitter)
        snaps_layout = QVBoxLayout(snaps_pane)
        snaps_layout.setContentsMargins(0, 0, 0, 0)
        self.snapshots_table = QTableWidget(snaps_pane)
        self.snapshots_table.setColumnCount(3)
        self.snapshots_table.setHorizontalHeaderLabels(["ID", "Created", "Records"])
        self.snapshots_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.snapshots_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.snapshots_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        # Sized to content: a stretched ID column used to squeeze "Created At" to "2026-12-08T1...".
        self.snapshots_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.snapshots_table.horizontalHeader().setStretchLastSection(True)
        self.snapshots_table.verticalHeader().setVisible(False)
        snaps_title = QLabel("Snapshots", snaps_pane)
        snaps_title.setProperty("role", "sectionTitle")
        snaps_layout.addWidget(snaps_title)
        snaps_layout.addWidget(self.snapshots_table)

        recs_pane = QWidget(self.main_splitter)
        recs_layout = QVBoxLayout(recs_pane)
        recs_layout.setContentsMargins(0, 0, 0, 0)
        self.records_table = QTableWidget(recs_pane)
        self.records_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.records_table.setAlternatingRowColors(True)
        self.records_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.records_table.verticalHeader().setVisible(False)
        recs_title = QLabel("Records in the selected snapshot", recs_pane)
        recs_title.setProperty("role", "sectionTitle")
        recs_layout.addWidget(recs_title)
        recs_layout.addWidget(self.records_table, 1)

        root.addWidget(self.main_splitter, 1)
        self.empty_state = EmptyState(
            "scroll-text", "No snapshots yet",
            "Each saved scan adds one here. Run a scan on the Scanner page, or load the demo catalogue.",
            icon_color=theme.current_tokens().text_muted, parent=self)
        self.empty_state.hide()
        root.addWidget(self.empty_state, 1)

        self.btn_refresh.clicked.connect(self.refresh_history)
        self.btn_copy_legacy.clicked.connect(self.copy_legacy_history)
        self.btn_compare.clicked.connect(self.compare_selected_snapshots)
        self.btn_export_json.clicked.connect(lambda: self._export_dialog("json"))
        self.btn_export_csv.clicked.connect(lambda: self._export_dialog("csv"))
        self.snapshots_table.itemSelectionChanged.connect(self._on_snapshot_selection)

    def refresh_theme(self) -> None:
        """Re-tint the empty-state icon for the current theme."""
        self.empty_state.set_icon_color(theme.current_tokens().text_muted)

    def set_config(self, cfg: PlumbScoutConfig) -> None:
        """Update active configuration (including extraction price_fields and history_dir)."""
        self._config = cfg
        self._history_dir = cfg.snapshot.history_dir

    def set_history_dir(self, path) -> None:
        """Point history storage at path and refresh the listing."""
        self._history_dir = Path(path)
        self._config = PlumbScoutConfig.from_dict({**config_to_dict(self._config), "history_dir": str(self._history_dir)})

    def refresh_history(self) -> None:
        """Reload snapshot metadata from the history directory."""
        history = SnapshotHistory(self._config.snapshot)
        entries = history.list_snapshots()
        self.snapshots_table.setRowCount(len(entries))
        for row, meta in enumerate(entries):
            self.snapshots_table.setItem(row, 0, QTableWidgetItem(str(meta.get("id", ""))))
            self.snapshots_table.setItem(row, 1, QTableWidgetItem(str(meta.get("created_at", ""))))
            self.snapshots_table.setItem(
                row,
                2,
                QTableWidgetItem(str(meta.get("record_count", 0))),
            )
        if entries:
            self.snapshots_table.selectRow(0)
        # Row 0 may already have been selected before the reload, in which case Qt
        # emits no selection change; sync the detail table explicitly so it never
        # shows records from a snapshot that is no longer in that row.
        self._on_snapshot_selection()
        self._update_legacy_notice(bool(entries))
        self.main_splitter.setVisible(bool(entries))
        self.empty_state.setVisible(not entries)
        for button in (self.btn_compare, self.btn_export_json, self.btn_export_csv):
            button.setEnabled(bool(entries))

    def _update_legacy_notice(self, has_entries: bool) -> None:
        self.legacy_source = None if has_entries else find_legacy_history(self._history_dir, self.legacy_candidates)
        if self.legacy_source is not None:
            self.legacy_label.setText(
                f"No snapshots in {self._history_dir}, but {self.legacy_source} has snapshots, possibly "
                "from an older version. If they belong to this catalogue, copy them here; otherwise "
                "the next scan starts a new baseline."
            )
        self.legacy_notice.setVisible(self.legacy_source is not None)

    def copy_legacy_history(self) -> int:
        """Copy the detected old history into the current history folder (user-triggered only)."""
        if self.legacy_source is None:
            return 0
        try:
            copied = copy_history(self.legacy_source, self._history_dir)
        except (OSError, ValueError) as exc:
            self.legacy_label.setText(f"Could not copy the old history: {exc}")
            return 0
        self.refresh_history()
        return copied

    def inspect_snapshot(self, snap_id: str) -> None:
        """Load one snapshot's records into the detail table."""
        history = SnapshotHistory(self._config.snapshot)
        snap = history.load_snapshot(snap_id)
        if not snap:
            self.records_table.setRowCount(0)
            return
        records = snap.get("records", [])
        self._fill_records_table(records)

    def compare_selected_snapshots(self) -> Optional[Dict[str, Any]]:
        """Compare exactly two selected snapshots and emit compareRequested."""
        ids = self._selected_snapshot_ids()
        if len(ids) != 2:
            return None
        history = SnapshotHistory(self._config.snapshot)
        created = {
            self.snapshots_table.item(row, 0).text(): self.snapshots_table.item(row, 1).text()
            for row in range(self.snapshots_table.rowCount())
        }
        a, b = ids[0], ids[1]
        if (created.get(a) or "") >= (created.get(b) or ""):
            current_id, previous_id = a, b
        else:
            current_id, previous_id = b, a
        diff = compare_snapshots_by_id(
            history,
            current_id,
            previous_id,
            price_fields=self._config.extraction.price_fields,
        )
        if diff:
            self.compareRequested.emit(diff)
        return diff

    def export_history_to_file(self, path: str, fmt: str) -> None:
        """Export aggregated history JSON or CSV to path."""
        history = SnapshotHistory(self._config.snapshot)
        content = history.export_json() if fmt.lower() == "json" else history.export_csv()
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(content)

    def _fill_records_table(self, records: List[Dict[str, Any]]) -> None:
        if not records:
            self.records_table.setRowCount(0)
            self.records_table.setColumnCount(0)
            return
        sample = records[0].get("data", {})
        columns = ["unique_key"] + sorted(sample.keys())
        self.records_table.setColumnCount(len(columns))
        self.records_table.setHorizontalHeaderLabels(columns)
        self.records_table.setRowCount(len(records))
        for r_idx, rec in enumerate(records):
            data = rec.get("data", {})
            for c_idx, col in enumerate(columns):
                val = rec.get("unique_key", "") if col == "unique_key" else data.get(col, "")
                text = format_cell(col, val, self._config.extraction.price_fields) if col != "unique_key" else str(val)
                self.records_table.setItem(r_idx, c_idx, QTableWidgetItem(text))

    def _selected_snapshot_ids(self) -> List[str]:
        ids: List[str] = []
        for item in self.snapshots_table.selectedItems():
            if item.column() == 0 and item.text() not in ids:
                ids.append(item.text())
        return ids

    def _on_snapshot_selection(self) -> None:
        selected = self._selected_snapshot_ids()
        if len(selected) == 1:
            self.inspect_snapshot(selected[0])
        elif not selected:
            self.records_table.setRowCount(0)

    def _export_dialog(self, fmt: str) -> None:
        if fmt == "json":
            path, _ = QFileDialog.getSaveFileName(
                self, "Export JSON", "history.json", "JSON Files (*.json)"
            )
        else:
            path, _ = QFileDialog.getSaveFileName(
                self, "Export CSV", "history.csv", "CSV Files (*.csv)"
            )
        if path:
            self.export_history_to_file(path, fmt)