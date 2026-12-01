"""Visual Selector Template Gallery dialog for PlumbScout."""

from __future__ import annotations

from typing import List, Optional, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..diff_service import preview_html_table
from ..templates import SelectorTemplate, list_templates


class TemplateGalleryDialog(QDialog):
    """Browse built-in catalogue schema templates, preview sample tables, and apply one."""

    templateApplied = Signal(object, bool)

    def __init__(
        self,
        templates: Optional[Sequence[SelectorTemplate]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._all_templates: List[SelectorTemplate] = list(templates) if templates is not None else list_templates()
        self._filtered: List[SelectorTemplate] = []
        self._selected: Optional[SelectorTemplate] = None

        self.setWindowTitle("Selector Template Gallery")
        self.setModal(True)
        self.resize(760, 480)

        self._build_ui()
        self.apply_filter("")

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        search_row = QHBoxLayout()
        search_row.addWidget(QLabel("Filter templates:", self))
        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Search by name, category, or field…")
        search_row.addWidget(self.search_edit, 1)
        root.addLayout(search_row)

        body = QHBoxLayout()
        self.list_widget = QListWidget(self)
        self.list_widget.setMinimumWidth(240)
        body.addWidget(self.list_widget, 1)

        right = QVBoxLayout()
        self.title_label = QLabel("Select a template", self)
        self.title_label.setStyleSheet("font-weight: bold; font-size: 15px;")
        self.desc_label = QLabel("", self)
        self.desc_label.setWordWrap(True)
        self.schema_label = QLabel("", self)
        self.schema_label.setWordWrap(True)

        self.preview_table = QTableWidget(self)
        self.preview_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.preview_table.setAlternatingRowColors(True)
        self.preview_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        right.addWidget(self.title_label)
        right.addWidget(self.desc_label)
        right.addWidget(self.schema_label)
        right.addWidget(QLabel("Sample Table Preview", self))
        right.addWidget(self.preview_table, 1)
        body.addLayout(right, 2)
        root.addLayout(body, 1)

        footer = QHBoxLayout()
        self.chk_load_sample = QCheckBox("Also load sample HTML into editor", self)
        self.chk_load_sample.setChecked(True)
        self.btn_apply = QPushButton("Apply Template", self)
        self.btn_cancel = QPushButton("Cancel", self)
        footer.addWidget(self.chk_load_sample)
        footer.addStretch(1)
        footer.addWidget(self.btn_cancel)
        footer.addWidget(self.btn_apply)
        root.addLayout(footer)

        self.search_edit.textChanged.connect(self.apply_filter)
        self.list_widget.currentRowChanged.connect(self._on_row_changed)
        self.list_widget.itemDoubleClicked.connect(lambda _item: self.apply_selected())
        self.btn_apply.clicked.connect(self.apply_selected)
        self.btn_cancel.clicked.connect(self.reject)

    @property
    def selected_template(self) -> Optional[SelectorTemplate]:
        return self._selected

    def apply_filter(self, query: str) -> int:
        tokens = [t for t in (query or "").strip().lower().split() if t]
        self._filtered = [
            tmpl for tmpl in self._all_templates
            if all(
                tok in f"{tmpl.id} {tmpl.name} {tmpl.category} {tmpl.description} {' '.join(tmpl.schema.keys())}".lower()
                for tok in tokens
            )
        ]
        self.list_widget.clear()
        for tmpl in self._filtered:
            item = QListWidgetItem(f"[{tmpl.category}] {tmpl.name}")
            item.setData(Qt.ItemDataRole.UserRole, tmpl.id)
            self.list_widget.addItem(item)
        if self._filtered:
            self.list_widget.setCurrentRow(0)
        else:
            self._show_template(None)
        return len(self._filtered)

    def select_template(self, template_id: str) -> bool:
        for idx, tmpl in enumerate(self._filtered):
            if tmpl.id == template_id:
                self.list_widget.setCurrentRow(idx)
                return True
        return False

    def apply_selected(self) -> Optional[SelectorTemplate]:
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self._filtered):
            return None
        tmpl = self._filtered[row]
        self._selected = tmpl
        self.templateApplied.emit(tmpl, self.chk_load_sample.isChecked())
        self.accept()
        return tmpl

    def _on_row_changed(self, row: int) -> None:
        if 0 <= row < len(self._filtered):
            self._show_template(self._filtered[row])
        else:
            self._show_template(None)

    def _show_template(self, tmpl: Optional[SelectorTemplate]) -> None:
        if tmpl is None:
            self.title_label.setText("No matching templates")
            self.desc_label.setText("")
            self.schema_label.setText("")
            self.preview_table.setRowCount(0)
            self.preview_table.setColumnCount(0)
            self.btn_apply.setEnabled(False)
            return

        self.btn_apply.setEnabled(True)
        self.title_label.setText(f"{tmpl.name} ({tmpl.category})")
        self.desc_label.setText(tmpl.description)
        fields_desc = ", ".join(f"{k}:{v}" for k, v in tmpl.schema.items())
        self.schema_label.setText(
            f"Fields: {fields_desc} | Price: {', '.join(tmpl.price_fields)} | Key: {', '.join(tmpl.unique_key_fields)}"
        )

        preview = preview_html_table(tmpl.sample_html)
        rows = preview.get("rows", [])
        col_count = preview.get("col_count", 0)
        self.preview_table.setColumnCount(col_count)
        self.preview_table.setRowCount(len(rows))
        self.preview_table.setHorizontalHeaderLabels([f"Col {i}" for i in range(col_count)])
        for r_idx, row in enumerate(rows):
            for c_idx in range(col_count):
                text = row[c_idx] if c_idx < len(row) else ""
                self.preview_table.setItem(r_idx, c_idx, QTableWidgetItem(text))
