"""Snapshot history browser with inspection, compare, and export."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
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

from ..config import PlumbScoutConfig, create_default_config
from ..diff_service import compare_snapshots_by_id
from ..snapshot import SnapshotHistory


class HistoryPanelWidget(QWidget):
    """List snapshots, inspect records, compare two selections, and export history."""

    compareRequested = Signal(dict)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._config: PlumbScoutConfig = create_default_config()
        self._history_dir = self._config.snapshot.history_dir
        self._build_ui()
        self.refresh_history()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        toolbar = QHBoxLayout()
        self.btn_refresh = QPushButton("Refresh", self)
        self.btn_compare = QPushButton("Compare Selected", self)
        self.btn_export_json = QPushButton("Export History JSON", self)
        self.btn_export_csv = QPushButton("Export History CSV", self)
        toolbar.addWidget(self.btn_refresh)
        toolbar.addWidget(self.btn_compare)
        toolbar.addStretch(1)
        toolbar.addWidget(self.btn_export_json)
        toolbar.addWidget(self.btn_export_csv)
        root.addLayout(toolbar)

        self.main_splitter = QSplitter(Qt.Orientation.Vertical, self)

        snaps_pane = QWidget(self.main_splitter)
        snaps_layout = QVBoxLayout(snaps_pane)
        snaps_layout.setContentsMargins(0, 0, 0, 0)
        self.snapshots_table = QTableWidget(snaps_pane)
        self.snapshots_table.setColumnCount(3)
        self.snapshots_table.setHorizontalHeaderLabels(["ID", "Created At", "Records"])
        self.snapshots_table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.snapshots_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.snapshots_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.snapshots_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        snaps_layout.addWidget(QLabel("Snapshots", snaps_pane))
        snaps_layout.addWidget(self.snapshots_table)

        recs_pane = QWidget(self.main_splitter)
        recs_layout = QVBoxLayout(recs_pane)
        recs_layout.setContentsMargins(0, 0, 0, 0)
        self.records_table = QTableWidget(recs_pane)
        self.records_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.records_table.setAlternatingRowColors(True)
        self.records_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        recs_layout.addWidget(QLabel("Selected Snapshot Records", recs_pane))
        recs_layout.addWidget(self.records_table, 1)

        root.addWidget(self.main_splitter, 1)

        self.btn_refresh.clicked.connect(self.refresh_history)
        self.btn_compare.clicked.connect(self.compare_selected_snapshots)
        self.btn_export_json.clicked.connect(lambda: self._export_dialog("json"))
        self.btn_export_csv.clicked.connect(lambda: self._export_dialog("csv"))
        self.snapshots_table.itemSelectionChanged.connect(self._on_snapshot_selection)

    def set_config(self, cfg: PlumbScoutConfig) -> None:
        """Update active configuration (including extraction price_fields and history_dir)."""
        self._config = cfg
        self._history_dir = cfg.snapshot.history_dir

    def set_history_dir(self, path) -> None:
        """Point history storage at path and refresh the listing."""
        self._history_dir = Path(path)
        flat = {
            "schema": dict(self._config.extraction.schema),
            "required_fields": sorted(self._config.extraction.required_fields),
            "price_fields": sorted(self._config.extraction.price_fields),
            "unique_key_fields": sorted(self._config.extraction.unique_key_fields),
            "column_indexes": dict(self._config.extraction.column_indexes),
            "decimal_separator": self._config.extraction.decimal_separator,
            "allowlist": sorted(self._config.retrieval.allowlist),
            "max_redirects": self._config.retrieval.max_redirects,
            "pacing_delay": self._config.retrieval.pacing_delay,
            "cache_dir": str(self._config.retrieval.cache_dir or ""),
            "history_dir": str(self._history_dir),
            "export_formats": sorted(self._config.snapshot.export_formats),
            "deterministic_reporting": self._config.snapshot.deterministic_reporting,
        }
        self._config = PlumbScoutConfig.from_dict(flat)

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
                self.records_table.setItem(r_idx, c_idx, QTableWidgetItem(str(val)))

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
                self, "Export History JSON", "history.json", "JSON Files (*.json)"
            )
        else:
            path, _ = QFileDialog.getSaveFileName(
                self, "Export History CSV", "history.csv", "CSV Files (*.csv)"
            )
        if path:
            self.export_history_to_file(path, fmt)