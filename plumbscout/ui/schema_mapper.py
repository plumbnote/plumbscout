"""Schema mapping and HTML table extraction preview."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QUndoCommand, QUndoStack
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import ConfigValidationError, PlumbScoutConfig, config_to_dict, create_default_config, load_config
from ..diff_service import preview_html_table
from ..retrieval import decode_html
from ..extraction import Extractor, ValidationError
from ..templates import SelectorTemplate
from . import theme
from .template_gallery import TemplateGalleryDialog


SchemaRowState = Tuple[str, str, int, bool, bool, bool]


class _SchemaStateCommand(QUndoCommand):
    """Undo/redo command storing before/after schema table snapshots."""

    def __init__(
        self,
        mapper: "SchemaMapperWidget",
        before: List[SchemaRowState],
        after: List[SchemaRowState],
        description: str,
    ) -> None:
        super().__init__(description)
        self._mapper = mapper
        self._before = list(before)
        self._after = list(after)
        self._first_redo = True

    def undo(self) -> None:
        self._mapper._apply_row_snapshot(self._before)

    def redo(self) -> None:
        if self._first_redo:
            self._first_redo = False
            return
        self._mapper._apply_row_snapshot(self._after)


class SchemaMapperWidget(QWidget):
    """Map HTML table columns to extraction schema and preview extracted records."""

    configChanged = Signal(object)
    fullConfigLoaded = Signal(object, str)  # config, file path
    htmlLoaded = Signal(str)
    demoRequested = Signal()  # the main window owns the one demo loader
    demoComparisonRequested = Signal()

    _TYPE_OPTIONS = ("str", "int", "float", "decimal")
    _SCHEMA_HEADERS = (
        "Field name",
        "Type",
        "Column index",
        "Required",
        "Price",
        "Unique key",
    )

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._base_config: PlumbScoutConfig = create_default_config()
        self._config_provider = None
        self._html_text = ""
        self._restoring_snapshot = False
        self._last_row_snapshot: List[SchemaRowState] = []
        self.undo_stack = QUndoStack(self)
        self._build_ui()
        self.set_config(self._base_config)

    def set_config_provider(self, provider) -> None:
        """Register a callback returning the active merged PlumbScoutConfig for saving."""
        self._config_provider = provider

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        btn_row = QHBoxLayout()
        self.btn_load_html = QPushButton("Open HTML file", self)
        self.btn_load_demo = QPushButton("Load demo", self)
        self.btn_demo_compare = QPushButton("Run demo comparison", self)
        self.btn_demo_compare.setToolTip("Scan this week's and next week's sample price lists and show what changed.")
        self.btn_templates = QPushButton("Column layouts…", self)
        self.btn_load_config = QPushButton("Load config JSON", self)
        self.btn_save_config = QPushButton("Save config JSON", self)
        btn_row.addWidget(self.btn_load_html)
        btn_row.addWidget(self.btn_load_demo)
        btn_row.addWidget(self.btn_demo_compare)
        btn_row.addWidget(self.btn_templates)
        btn_row.addWidget(self.btn_load_config)
        btn_row.addWidget(self.btn_save_config)
        btn_row.addStretch(1)
        root.addLayout(btn_row)

        self.html_editor = QPlainTextEdit(self)
        self.html_editor.setPlaceholderText("Paste or load supplier catalogue HTML…")
        self.html_editor.setMinimumHeight(120)
        root.addWidget(theme.section_label("HTML source", self))
        root.addWidget(self.html_editor)

        inspect_row = QHBoxLayout()
        self.btn_inspect = QPushButton("Inspect table", self)
        inspect_row.addWidget(self.btn_inspect)
        inspect_row.addSpacing(16)
        # Without it "1.049" is read as 1.049; a German list means 1049.
        self.decimal_combo = QComboBox(self)
        self.decimal_combo.addItem("Detect per cell", None)
        self.decimal_combo.addItem("Comma (1.049,50)", ",")
        self.decimal_combo.addItem("Dot (1,049.50)", ".")
        self.decimal_combo.setAccessibleName("Decimal separator for prices")
        decimal_label = QLabel("Decimal separator:", self)
        decimal_label.setBuddy(self.decimal_combo)
        inspect_row.addWidget(decimal_label)
        inspect_row.addWidget(self.decimal_combo)
        inspect_row.addStretch(1)
        root.addLayout(inspect_row)

        self.main_splitter = QSplitter(Qt.Orientation.Vertical, self)

        raw_pane = QWidget(self.main_splitter)
        raw_layout = QVBoxLayout(raw_pane)
        raw_layout.setContentsMargins(0, 0, 0, 0)
        self.raw_table = QTableWidget(raw_pane)
        self.raw_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.raw_table.setAlternatingRowColors(True)
        self.raw_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        raw_layout.addWidget(theme.section_label("Raw table", raw_pane))
        raw_layout.addWidget(self.raw_table)

        schema_pane = QWidget(self.main_splitter)
        schema_layout = QVBoxLayout(schema_pane)
        schema_layout.setContentsMargins(0, 0, 0, 0)
        schema_toolbar = QHBoxLayout()
        self.btn_add_field = QPushButton("Add field", schema_pane)
        self.btn_remove_field = QPushButton("Remove field", schema_pane)
        self.btn_remove_field.setProperty("variant", "ghost")
        self.btn_undo = QPushButton("Undo", schema_pane)
        self.btn_redo = QPushButton("Redo", schema_pane)
        self.btn_undo.setEnabled(False)
        self.btn_redo.setEnabled(False)
        self.btn_run_preview = QPushButton("Run extraction preview", schema_pane)
        self.btn_run_preview.setProperty("variant", "primary")
        schema_toolbar.addWidget(self.btn_add_field)
        schema_toolbar.addWidget(self.btn_remove_field)
        schema_toolbar.addWidget(self.btn_undo)
        schema_toolbar.addWidget(self.btn_redo)
        schema_toolbar.addStretch(1)
        schema_toolbar.addWidget(self.btn_run_preview)
        schema_layout.addLayout(schema_toolbar)

        self.schema_table = QTableWidget(schema_pane)
        self.schema_table.setColumnCount(len(self._SCHEMA_HEADERS))
        self.schema_table.setHorizontalHeaderLabels(list(self._SCHEMA_HEADERS))
        self.schema_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        schema_layout.addWidget(theme.section_label("Field mapping", schema_pane))
        schema_layout.addWidget(self.schema_table)

        extracted_pane = QWidget(self.main_splitter)
        extracted_layout = QVBoxLayout(extracted_pane)
        extracted_layout.setContentsMargins(0, 0, 0, 0)
        self.validation_label = QLabel("Validation: —", extracted_pane)
        self.validation_label.setProperty("role", "muted")
        self.validation_label.setWordWrap(True)
        extracted_layout.addWidget(self.validation_label)

        self.extracted_table = QTableWidget(extracted_pane)
        self.extracted_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.extracted_table.setAlternatingRowColors(True)
        self.extracted_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        extracted_layout.addWidget(theme.section_label("Extracted preview", extracted_pane))
        extracted_layout.addWidget(self.extracted_table, 1)

        root.addWidget(self.main_splitter, 1)

        self.btn_load_html.clicked.connect(self._on_load_html_clicked)
        self.btn_load_demo.clicked.connect(self.demoRequested.emit)
        self.btn_demo_compare.clicked.connect(self.demoComparisonRequested.emit)
        self.decimal_combo.currentIndexChanged.connect(self._emit_config_changed)
        self.btn_templates.clicked.connect(self._on_open_template_gallery)
        self.btn_load_config.clicked.connect(self._on_load_config_clicked)
        self.btn_save_config.clicked.connect(self._on_save_config_clicked)
        self.btn_inspect.clicked.connect(self._on_inspect_table)
        self.btn_add_field.clicked.connect(self._on_add_field)
        self.btn_remove_field.clicked.connect(self._on_remove_field)
        self.btn_undo.clicked.connect(self.undo)
        self.btn_redo.clicked.connect(self.redo)
        self.btn_run_preview.clicked.connect(self._on_run_preview)
        self.schema_table.itemChanged.connect(self._on_schema_item_changed)
        self.undo_stack.canUndoChanged.connect(self.btn_undo.setEnabled)
        self.undo_stack.canRedoChanged.connect(self.btn_redo.setEnabled)

    def get_config(self) -> PlumbScoutConfig:
        """Build a PlumbScoutConfig from the schema mapping table."""
        flat = self._extraction_flat_dict()
        merged = self._merge_flat_config(flat)
        return PlumbScoutConfig.from_dict(merged)

    def set_config(self, cfg: PlumbScoutConfig) -> None:
        """Populate the schema table from a PlumbScoutConfig."""
        self._base_config = cfg
        self._restoring_snapshot = True
        try:
            self._populate_schema_table(cfg)
            self._last_row_snapshot = self._capture_row_snapshot()
            self.undo_stack.clear()
        finally:
            self._restoring_snapshot = False

    def can_undo(self) -> bool:
        return self.undo_stack.canUndo()

    def can_redo(self) -> bool:
        return self.undo_stack.canRedo()

    def undo(self) -> None:
        if self.undo_stack.canUndo():
            self.undo_stack.undo()

    def redo(self) -> None:
        if self.undo_stack.canRedo():
            self.undo_stack.redo()

    def create_template_gallery(self) -> TemplateGalleryDialog:
        dlg = TemplateGalleryDialog(parent=self)
        dlg.templateApplied.connect(self.apply_template)
        return dlg

    def apply_template(self, tmpl: SelectorTemplate, load_sample_html: bool = True) -> None:
        """Apply a SelectorTemplate onto the schema table (undoable)."""
        before = self._capture_row_snapshot()
        ext = tmpl.to_extraction_config()
        after: List[SchemaRowState] = [
            (
                field_name,
                ext.schema[field_name],
                ext.column_indexes.get(field_name, idx),
                field_name in ext.required_fields,
                field_name in ext.price_fields,
                field_name in ext.unique_key_fields,
            )
            for idx, field_name in enumerate(ext.schema.keys())
        ]
        self._apply_row_snapshot(after)
        if before != after:
            self.undo_stack.push(_SchemaStateCommand(self, before, after, f"Apply template: {tmpl.name}"))
        if load_sample_html and tmpl.sample_html:
            self.load_html_text(tmpl.sample_html)
            self._on_inspect_table()
            self.run_preview()

    def _capture_row_snapshot(self) -> List[SchemaRowState]:
        rows: List[SchemaRowState] = []
        for row in range(self.schema_table.rowCount()):
            name_item = self.schema_table.item(row, 0)
            name = (name_item.text() if name_item else "").strip()
            type_combo = self._type_combo_at(row)
            field_type = type_combo.currentText() if type_combo else "str"
            col_spin = self._col_spin_at(row)
            col_idx = int(col_spin.value()) if col_spin is not None else row
            rows.append(
                (
                    name,
                    field_type,
                    col_idx,
                    self._checkbox_at(row, 3).isChecked(),
                    self._checkbox_at(row, 4).isChecked(),
                    self._checkbox_at(row, 5).isChecked(),
                )
            )
        return rows

    def _apply_row_snapshot(self, rows: List[SchemaRowState]) -> None:
        self._restoring_snapshot = True
        try:
            self.schema_table.blockSignals(True)
            self.schema_table.setRowCount(0)
            for name, field_type, col_idx, req, price, ukey in rows:
                self._append_schema_row(
                    name,
                    field_type,
                    col_idx,
                    required=req,
                    price=price,
                    unique_key=ukey,
                )
            self.schema_table.blockSignals(False)
            self._last_row_snapshot = self._capture_row_snapshot()
        finally:
            self._restoring_snapshot = False
        try:
            cfg = self.get_config()
        except ConfigValidationError:
            return
        self._base_config = cfg
        self.configChanged.emit(cfg)

    def _record_undo_edit(self, description: str) -> None:
        if self._restoring_snapshot:
            return
        current = self._capture_row_snapshot()
        if current != self._last_row_snapshot:
            before = list(self._last_row_snapshot)
            self._last_row_snapshot = list(current)
            self.undo_stack.push(_SchemaStateCommand(self, before, current, description))

    def load_html_text(self, html: str) -> None:
        """Set HTML editor text and emit htmlLoaded (no file dialogs)."""
        self._html_text = html
        self.html_editor.setPlainText(html)
        self.htmlLoaded.emit(html)

    def load_html_file(self, path: str) -> bool:
        """Read a saved page from disk into the editor (no file dialogs); non-UTF-8 pages are decoded too."""
        try:
            text, warning = decode_html(Path(path).read_bytes())
        except OSError as exc:
            self.validation_label.setText(f"Validation: failed to load HTML — {exc}")
            return False
        self.load_html_text(text)
        if warning:
            self.validation_label.setText(f"Validation: {warning}")
        return True

    def run_preview(self) -> List[Dict[str, Any]]:
        """Run extraction against current HTML and schema; return record dicts."""
        self._html_text = self.html_editor.toPlainText()
        return self._run_extraction()

    def save_config_to_file(self, path: str) -> None:
        """Write flat JSON config to path (no dialogs)."""
        if self._config_provider is not None:
            merged_cfg = self._config_provider()
            self._base_config = merged_cfg
        data = self._merge_flat_config(self._extraction_flat_dict())
        # Folders inside the config's own folder are written relative, as load_config reads them.
        base = Path(path).resolve().parent
        for key in ("history_dir", "cache_dir"):
            if data.get(key):
                try:
                    data[key] = Path(data[key]).resolve().relative_to(base).as_posix()
                except ValueError:
                    pass  # outside the config folder: keep the absolute path
        Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")

    def load_config_from_file(self, path: str) -> None:
        """Load flat JSON config from path (no dialogs)."""
        cfg = load_config(path)
        self.set_config(cfg)
        self.fullConfigLoaded.emit(cfg, str(path))

    def set_base_config(self, cfg: PlumbScoutConfig) -> None:
        """Replace the non-schema settings (retrieval, history, alerts...) kept for saving."""
        self._base_config = cfg

    def _merge_flat_config(self, extraction_part: Dict[str, Any]) -> Dict[str, Any]:
        """The base config (every key it was loaded with, ``alerts`` included) with this table's schema."""
        return {**config_to_dict(self._base_config), **extraction_part}

    def _extraction_flat_dict(self) -> Dict[str, Any]:
        schema: Dict[str, str] = {}
        column_indexes: Dict[str, int] = {}
        required_fields: List[str] = []
        price_fields: List[str] = []
        unique_key_fields: List[str] = []

        for row in range(self.schema_table.rowCount()):
            name_item = self.schema_table.item(row, 0)
            name = (name_item.text() if name_item else "").strip()
            if not name:
                continue
            type_combo = self._type_combo_at(row)
            field_type = type_combo.currentText() if type_combo else "str"
            schema[name] = field_type
            col_spin = self._col_spin_at(row)
            if col_spin is not None:
                column_indexes[name] = int(col_spin.value())
            if self._checkbox_at(row, 3).isChecked():
                required_fields.append(name)
            if self._checkbox_at(row, 4).isChecked():
                price_fields.append(name)
            if self._checkbox_at(row, 5).isChecked():
                unique_key_fields.append(name)

        return {
            "schema": schema,
            "required_fields": sorted(required_fields),
            "price_fields": sorted(price_fields),
            "unique_key_fields": sorted(unique_key_fields) or sorted(schema.keys())[:1],
            "column_indexes": column_indexes,
            "decimal_separator": self.decimal_combo.currentData(),
        }

    def _populate_schema_table(self, cfg: PlumbScoutConfig) -> None:
        self.schema_table.blockSignals(True)
        self.schema_table.setRowCount(0)
        ext = cfg.extraction
        self.decimal_combo.blockSignals(True)
        self.decimal_combo.setCurrentIndex(max(0, self.decimal_combo.findData(ext.decimal_separator)))
        self.decimal_combo.blockSignals(False)
        for idx, field_name in enumerate(ext.schema.keys()):
            self._append_schema_row(
                field_name,
                ext.schema[field_name],
                ext.column_indexes.get(field_name, idx),
                required=field_name in ext.required_fields,
                price=field_name in ext.price_fields,
                unique_key=field_name in ext.unique_key_fields,
            )
        self.schema_table.blockSignals(False)

    def _append_schema_row(
        self,
        name: str,
        field_type: str,
        col_index: int,
        *,
        required: bool = False,
        price: bool = False,
        unique_key: bool = False,
    ) -> None:
        row = self.schema_table.rowCount()
        self.schema_table.insertRow(row)
        self.schema_table.setItem(row, 0, QTableWidgetItem(name))
        type_combo = QComboBox(self.schema_table)
        type_combo.addItems(list(self._TYPE_OPTIONS))
        if field_type in self._TYPE_OPTIONS:
            type_combo.setCurrentText(field_type)
        self.schema_table.setCellWidget(row, 1, type_combo)
        type_combo.currentTextChanged.connect(self._emit_config_changed)
        col_spin = QSpinBox(self.schema_table)
        col_spin.setRange(0, 999)
        col_spin.setValue(int(col_index))
        col_spin.valueChanged.connect(self._emit_config_changed)
        self.schema_table.setCellWidget(row, 2, col_spin)
        for col, checked in ((3, required), (4, price), (5, unique_key)):
            cb = QCheckBox(self.schema_table)
            cb.setChecked(checked)
            cb.stateChanged.connect(self._emit_config_changed)
            wrap = QWidget(self.schema_table)
            lay = QHBoxLayout(wrap)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(cb)
            self.schema_table.setCellWidget(row, col, wrap)

    def _type_combo_at(self, row: int) -> Optional[QComboBox]:
        w = self.schema_table.cellWidget(row, 1)
        return w if isinstance(w, QComboBox) else None

    def _col_spin_at(self, row: int) -> Optional[QSpinBox]:
        w = self.schema_table.cellWidget(row, 2)
        return w if isinstance(w, QSpinBox) else None

    def _checkbox_at(self, row: int, col: int) -> QCheckBox:
        wrap = self.schema_table.cellWidget(row, col)
        if wrap is not None:
            cb = wrap.findChild(QCheckBox)
            if cb is not None:
                return cb
        fallback = QCheckBox()
        fallback.setChecked(False)
        return fallback

    def _fill_raw_table(self, rows: List[List[str]]) -> None:
        if not rows:
            self.raw_table.setRowCount(0)
            self.raw_table.setColumnCount(0)
            return
        col_count = max(len(r) for r in rows)
        self.raw_table.setColumnCount(col_count)
        self.raw_table.setRowCount(len(rows))
        self.raw_table.setHorizontalHeaderLabels([f"Col {i}" for i in range(col_count)])
        for r_idx, row in enumerate(rows):
            for c_idx in range(col_count):
                text = row[c_idx] if c_idx < len(row) else ""
                self.raw_table.setItem(r_idx, c_idx, QTableWidgetItem(text))

    def _fill_extracted_table(self, records: List[Dict[str, Any]], field_names: List[str]) -> None:
        columns = ["unique_key"] + field_names
        self.extracted_table.setColumnCount(len(columns))
        self.extracted_table.setHorizontalHeaderLabels(columns)
        self.extracted_table.setRowCount(len(records))
        for r_idx, rec in enumerate(records):
            for c_idx, col in enumerate(columns):
                val = rec.get(col, rec.get("_unique_key" if col == "unique_key" else col, ""))
                if col == "unique_key" and not val:
                    val = rec.get("_unique_key", "")
                self.extracted_table.setItem(r_idx, c_idx, QTableWidgetItem(str(val)))

    def _run_extraction(self) -> List[Dict[str, Any]]:
        try:
            cfg = self.get_config()
        except ConfigValidationError as exc:
            self.validation_label.setText(f"Validation: config error — {exc}")
            self._fill_extracted_table([], [])
            return []

        html = self._html_text or self.html_editor.toPlainText()
        if not html.strip():
            self.validation_label.setText("Validation: no HTML loaded.")
            self._fill_extracted_table([], [])
            return []

        try:
            extractor = Extractor(cfg.extraction)
            raw = extractor.extract_table(html)
        except ValidationError as exc:
            self.validation_label.setText(f"Validation: failed — {exc}")
            self._fill_extracted_table([], [])
            return []
        except ConfigValidationError as exc:
            self.validation_label.setText(f"Validation: config error — {exc}")
            self._fill_extracted_table([], [])
            return []

        records: List[Dict[str, Any]] = []
        field_names = list(cfg.extraction.schema.keys())
        for rec in raw:
            out = {k: v for k, v in rec.items() if not str(k).startswith("_")}
            out["unique_key"] = rec.get("_unique_key", "")
            records.append(out)

        self.validation_label.setText(
            f"Validation: OK — {len(records)} record(s) extracted."
        )
        self._fill_extracted_table(records, field_names)
        return records

    def _emit_config_changed(self, *_args: Any) -> None:
        if self._restoring_snapshot:
            return
        self._record_undo_edit("Edit schema")
        try:
            cfg = self.get_config()
        except ConfigValidationError:
            return
        self._base_config = cfg
        self.configChanged.emit(cfg)

    def _on_schema_item_changed(self, _item: QTableWidgetItem) -> None:
        self._emit_config_changed()

    def _on_open_template_gallery(self) -> None:
        dlg = self.create_template_gallery()
        dlg.exec()

    def _on_inspect_table(self) -> None:
        html = self.html_editor.toPlainText()
        self._html_text = html
        preview = preview_html_table(html)
        rows = preview.get("rows", preview) if isinstance(preview, dict) else preview
        self._fill_raw_table(list(rows))

    def _on_add_field(self) -> None:
        row = self.schema_table.rowCount()
        self._append_schema_row(f"field_{row + 1}", "str", row)
        self._emit_config_changed()

    def _on_remove_field(self) -> None:
        row = self.schema_table.currentRow()
        if row < 0 and self.schema_table.rowCount():
            row = self.schema_table.rowCount() - 1
        if row >= 0:
            self.schema_table.removeRow(row)
            self._emit_config_changed()

    def _on_run_preview(self) -> None:
        self.run_preview()

    def _on_load_html_clicked(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Load HTML Catalogue", "", "HTML Files (*.html *.htm);;All Files (*)"
        )
        if path:
            self.load_html_file(path)

    def _on_load_config_clicked(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Load config JSON", "", "JSON Files (*.json);;All Files (*)"
        )
        if path:
            try:
                self.load_config_from_file(path)
            except (OSError, ValueError, ConfigValidationError, json.JSONDecodeError) as exc:
                self.validation_label.setText(f"Validation: load failed — {exc}")

    def _on_save_config_clicked(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save config JSON", "plumbscout.json", "JSON Files (*.json)"
        )
        if path:
            try:
                self.save_config_to_file(path)
            except OSError as exc:
                self.validation_label.setText(f"Validation: save failed — {exc}")