"""Price diff table with KPIs, filters, and JSON/CSV export."""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..diff_service import _money
from ..alerts import AlertRules, AlertViolation, evaluate_diff_alerts
from ..diff_service import (
    export_diff_csv,
    export_diff_html,
    export_diff_json,
    export_diff_markdown,
)
from .theme import status_color


def format_cell(name: str, value: Any, price_fields: Any = ()) -> str:
    """A stored value as the CLI prints it: prices with two decimals (21.8 -> 21.80), None as (missing)."""
    if value is None:
        return "(missing)"
    return _money(value) if name in price_fields else str(value)


class DiffPanelWidget(QWidget):
    """Display catalogue diff rows with status colour coding and export actions."""

    _HEADERS = (
        "Status",
        "Unique Key",
        "Changed Fields",
        "Previous",
        "Current",
        "Price Delta",
        "% Change",
    )

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._diff_result: Dict[str, Any] = {}
        self._all_rows: List[Dict[str, Any]] = []
        self._alerts: List[AlertViolation] = []
        self.price_fields: List[str] = ["price"]  # set by the main window from the config
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        kpi_row = QHBoxLayout()
        self.lbl_added = QLabel("Added: 0", self)
        self.lbl_added.setObjectName("kpiAdded")
        self.lbl_changed = QLabel("Changed: 0", self)
        self.lbl_changed.setObjectName("kpiChanged")
        self.lbl_removed = QLabel("Removed: 0", self)
        self.lbl_removed.setObjectName("kpiRemoved")
        self.lbl_total = QLabel("Total: 0", self)
        self.lbl_total.setObjectName("kpiTotal")
        for w in (self.lbl_added, self.lbl_changed, self.lbl_removed, self.lbl_total):
            kpi_row.addWidget(w)
            kpi_row.addSpacing(20)
        kpi_row.addStretch(1)
        root.addLayout(kpi_row)

        alerts_row = QHBoxLayout()
        self.chk_alerts_enabled = QCheckBox("Alert Rules", self)
        self.chk_alerts_enabled.setChecked(True)
        self.spin_max_increase_pct = QDoubleSpinBox(self)
        self.spin_max_increase_pct.setRange(0.0, 1000.0)
        self.spin_max_increase_pct.setDecimals(1)
        self.spin_max_increase_pct.setSuffix("%")
        self.spin_max_increase_pct.setValue(10.0)
        self.spin_max_decrease_pct = QDoubleSpinBox(self)
        self.spin_max_decrease_pct.setRange(0.0, 100.0)
        self.spin_max_decrease_pct.setDecimals(1)
        self.spin_max_decrease_pct.setSuffix("%")
        self.spin_max_decrease_pct.setValue(20.0)
        self.spin_max_removed = QSpinBox(self)
        self.spin_max_removed.setRange(0, 10000)
        self.spin_max_removed.setValue(1)

        alerts_row.addWidget(self.chk_alerts_enabled)
        alerts_row.addSpacing(8)
        alerts_row.addWidget(QLabel("Max Rise:", self))
        alerts_row.addWidget(self.spin_max_increase_pct)
        alerts_row.addWidget(QLabel("Max Drop:", self))
        alerts_row.addWidget(self.spin_max_decrease_pct)
        alerts_row.addWidget(QLabel("Max Removed:", self))
        alerts_row.addWidget(self.spin_max_removed)
        alerts_row.addStretch(1)
        root.addLayout(alerts_row)

        self.alert_banner = QLabel("Alerts: 0 threshold violations", self)
        self.alert_banner.setWordWrap(True)
        root.addWidget(self.alert_banner)

        filter_row = QHBoxLayout()
        self.filter_combo = QComboBox(self)
        self.filter_combo.addItems(["All", "Added", "Changed", "Removed"])
        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Search unique key or fields…")
        filter_row.addWidget(QLabel("Status:", self))
        filter_row.addWidget(self.filter_combo)
        filter_row.addSpacing(12)
        filter_row.addWidget(QLabel("Search:", self))
        filter_row.addWidget(self.search_edit, 1)
        root.addLayout(filter_row)

        self.table = QTableWidget(self)
        self.table.setColumnCount(len(self._HEADERS))
        self.table.setHorizontalHeaderLabels(list(self._HEADERS))
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        root.addWidget(self.table, 1)

        export_row = QHBoxLayout()
        self.btn_export_json = QPushButton("Export Diff JSON", self)
        self.btn_export_csv = QPushButton("Export Diff CSV", self)
        self.btn_export_md = QPushButton("Export Diff Markdown", self)
        self.btn_export_html = QPushButton("Export Diff HTML", self)
        export_row.addWidget(self.btn_export_json)
        export_row.addWidget(self.btn_export_csv)
        export_row.addWidget(self.btn_export_md)
        export_row.addWidget(self.btn_export_html)
        export_row.addStretch(1)
        root.addLayout(export_row)

        self.filter_combo.currentTextChanged.connect(self.apply_filters)
        self.search_edit.textChanged.connect(self.apply_filters)
        self.chk_alerts_enabled.stateChanged.connect(self.evaluate_alerts)
        self.spin_max_increase_pct.valueChanged.connect(self.evaluate_alerts)
        self.spin_max_decrease_pct.valueChanged.connect(self.evaluate_alerts)
        self.spin_max_removed.valueChanged.connect(self.evaluate_alerts)
        self.btn_export_json.clicked.connect(lambda: self._export_dialog("json"))
        self.btn_export_csv.clicked.connect(lambda: self._export_dialog("csv"))
        self.btn_export_md.clicked.connect(lambda: self._export_dialog("md"))
        self.btn_export_html.clicked.connect(lambda: self._export_dialog("html"))

    def set_diff_result(self, diff_result: Dict[str, Any]) -> None:
        """Load diff data and refresh KPIs and the table."""
        self._diff_result = diff_result or {}
        counts = self._diff_result.get("counts", {})
        self.lbl_added.setText(f"Added: {counts.get('added', 0)}")
        self.lbl_changed.setText(f"Changed: {counts.get('changed', 0)}")
        self.lbl_removed.setText(f"Removed: {counts.get('removed', 0)}")
        total = counts.get("total")
        if total is None:
            total = (
                counts.get("added", 0)
                + counts.get("changed", 0)
                + counts.get("removed", 0)
            )
            self.lbl_total.setText(f"Total changes: {total}")
        else:  # every product in the new scan, changed or not (the CLI's "N products in this scan")
            self.lbl_total.setText(f"Products in scan: {total}")

        rows = self._diff_result.get("rows")
        if not rows:
            rows = self._build_rows_from_keys(self._diff_result)
        self._all_rows = [self._normalize_row(r, self.price_fields) for r in rows]
        self.apply_filters()
        self.evaluate_alerts()

    def get_alert_rules(self) -> AlertRules:
        """Return current AlertRules from the rule threshold controls."""
        inc = self.spin_max_increase_pct.value()
        dec = self.spin_max_decrease_pct.value()
        rem = self.spin_max_removed.value()
        return AlertRules(
            enabled=self.chk_alerts_enabled.isChecked(),
            max_price_increase_pct=inc if inc > 0 else None,
            max_price_decrease_pct=dec if dec > 0 else None,
            max_removed_count=rem if rem > 0 else None,
        )

    def set_alert_rules(self, rules: AlertRules) -> None:
        """Populate threshold controls from AlertRules and re-evaluate."""
        self.chk_alerts_enabled.setChecked(bool(rules.enabled))
        self.spin_max_increase_pct.setValue(float(rules.max_price_increase_pct or 0.0))
        self.spin_max_decrease_pct.setValue(float(rules.max_price_decrease_pct or 0.0))
        self.spin_max_removed.setValue(int(rules.max_removed_count or 0))
        self.evaluate_alerts()

    def current_alerts(self) -> List[AlertViolation]:
        """Return the latest list of triggered AlertViolation objects."""
        return list(self._alerts)

    def evaluate_alerts(self) -> List[AlertViolation]:
        """Evaluate AlertRules against the loaded diff and update the alert banner."""
        rules = self.get_alert_rules()
        self._alerts = evaluate_diff_alerts(self._diff_result, rules)
        if not rules.enabled:
            self.alert_banner.setText("Alerts: disabled")
            self.alert_banner.setStyleSheet("")
            self.alert_banner.setToolTip("")
            return []
        if not self._alerts:
            self.alert_banner.setText("Alerts: 0 threshold violations")
            self.alert_banner.setStyleSheet(f"color: {status_color('added')}; font-weight: bold;")
            self.alert_banner.setToolTip("")
            return []

        has_critical = any(v.severity == "critical" for v in self._alerts)
        color = status_color("removed" if has_critical else "changed")
        preview = "; ".join(v.message for v in self._alerts[:2])
        extra = f" (+{len(self._alerts) - 2} more)" if len(self._alerts) > 2 else ""
        self.alert_banner.setText(f"Alerts: {len(self._alerts)} violation(s) — {preview}{extra}")
        self.alert_banner.setStyleSheet(f"color: {color}; font-weight: bold;")
        self.alert_banner.setToolTip("\n".join(f"[{v.severity.upper()}] {v.message}" for v in self._alerts))
        return list(self._alerts)

    def apply_filters(self) -> None:
        """Apply status filter and search text to visible table rows."""
        status_filter = self.filter_combo.currentText()
        needle = self.search_edit.text().strip().lower()
        visible: List[Dict[str, Any]] = []
        for row in self._all_rows:
            status = str(row.get("status", ""))
            if status_filter != "All" and status != status_filter:
                continue
            if needle:
                hay = " ".join(
                    str(row.get(k, ""))
                    for k in (
                        "unique_key",
                        "changed_fields",
                        "previous",
                        "current",
                        "search",
                    )
                ).lower()
                if needle not in hay:
                    continue
            visible.append(row)

        self.table.setRowCount(len(visible))
        for r_idx, row in enumerate(visible):
            values = (
                row.get("status", ""),
                row.get("unique_key", ""),
                row.get("changed_fields", ""),
                row.get("previous", ""),
                row.get("current", ""),
                row.get("price_delta", ""),
                row.get("pct_change", ""),
            )
            color = self._status_color(str(values[0]))
            for c_idx, text in enumerate(values):
                item = QTableWidgetItem(str(text))
                if color is not None:
                    item.setForeground(color)
                self.table.setItem(r_idx, c_idx, item)

    def export_diff_to_file(self, path: str, fmt: str) -> None:
        """Write diff export to path using diff_service serializers (json/csv/md/html)."""
        fmt_l = fmt.lower().strip()
        if fmt_l == "json":
            content = export_diff_json(self._diff_result)
        elif fmt_l in ("md", "markdown"):
            content = export_diff_markdown(self._diff_result)
        elif fmt_l == "html":
            content = export_diff_html(self._diff_result)
        else:
            content = export_diff_csv(self._diff_result)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(content)

    def _export_dialog(self, fmt: str) -> None:
        dialog_map = {
            "json": ("Export Diff JSON", "diff.json", "JSON Files (*.json)"),
            "csv": ("Export Diff CSV", "diff.csv", "CSV Files (*.csv)"),
            "md": ("Export Diff Markdown", "diff_report.md", "Markdown Files (*.md)"),
            "html": ("Export Diff HTML", "diff_report.html", "HTML Files (*.html)"),
        }
        title, default_name, filt = dialog_map.get(fmt, dialog_map["csv"])
        path, _ = QFileDialog.getSaveFileName(self, title, default_name, filt)
        if path:
            self.export_diff_to_file(path, fmt)

    @staticmethod
    def _status_color(status: str) -> Optional[QColor]:
        color = status_color(status)
        return QColor(color) if color else None

    @staticmethod
    def _normalize_row(row: Dict[str, Any], price_fields: Any = ()) -> Dict[str, Any]:
        status_raw = str(row.get("status", "")).lower()
        status = {"added": "Added", "changed": "Changed", "removed": "Removed"}.get(
            status_raw, status_raw.capitalize()
        )
        changed = row.get("changed_fields", "")
        if isinstance(changed, list):
            changed = ", ".join(changed)
        previous = row.get("previous", row.get("previous_data", ""))
        current = row.get("current", row.get("current_data", ""))
        search = f"{json.dumps(previous, sort_keys=True, default=str)} {json.dumps(current, sort_keys=True, default=str)}"
        # A changed row shows only what changed, so the price columns stay on screen.
        only = row.get("changed_fields") if status_raw == "changed" and isinstance(row.get("changed_fields"), list) else None

        def readable(data: Any) -> Any:
            if not isinstance(data, dict):
                return data
            names = only if only is not None else sorted(data)
            return ", ".join(
                f"{name}: {format_cell(name, data.get(name), price_fields)}" for name in names
            )

        previous, current = readable(previous), readable(current)
        price_delta = row.get("price_delta", "")
        pct_change = row.get("pct_change", row.get("price_percent", ""))
        deltas = row.get("price_deltas") or {}
        if not price_delta and deltas:
            price_delta = DiffPanelWidget._format_delta_column(deltas, "delta")
        if not pct_change and deltas:
            pct_change = DiffPanelWidget._format_delta_column(deltas, "percent")
        return {
            "status": status,
            "unique_key": row.get("unique_key", ""),
            "changed_fields": changed,
            "previous": previous,
            "current": current,
            "price_delta": price_delta,
            "pct_change": pct_change,
            "search": search,
        }

    @staticmethod
    def _format_delta_column(deltas: Dict[str, Dict[str, Any]], key: str) -> str:
        if not deltas:
            return ""
        items = sorted(deltas.items())
        if len(items) == 1:
            val = items[0][1].get(key)
            if val is None:
                return ""
            try:  # signed and aligned: "+3.10", "-20.36%"
                if key == "percent":
                    return f"{float(val):+.2f}%"
                return ("+" if Decimal(str(val)) > 0 else "") + _money(val)
            except (InvalidOperation, ValueError):
                return str(val)
        return json.dumps({name: info.get(key) for name, info in items}, sort_keys=True)

    @staticmethod
    def _build_rows_from_keys(diff: Dict[str, Any]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        details = diff.get("details") or {}
        for key in diff.get("added", []) or []:
            detail = details.get(key, {})
            rows.append(
                {
                    "status": "Added",
                    "unique_key": key,
                    "changed_fields": "",
                    "previous": "",
                    "current": detail.get("current", detail.get("data", "")),
                    "price_delta": detail.get("price_delta", ""),
                    "pct_change": detail.get("pct_change", ""),
                }
            )
        for key in diff.get("changed", []) or []:
            detail = details.get(key, {})
            rows.append(
                {
                    "status": "Changed",
                    "unique_key": key,
                    "changed_fields": detail.get("changed_fields", ""),
                    "previous": detail.get("previous", ""),
                    "current": detail.get("current", ""),
                    "price_delta": detail.get("price_delta", ""),
                    "pct_change": detail.get("pct_change", ""),
                }
            )
        for key in diff.get("removed", []) or []:
            detail = details.get(key, {})
            rows.append(
                {
                    "status": "Removed",
                    "unique_key": key,
                    "changed_fields": "",
                    "previous": detail.get("previous", detail.get("data", "")),
                    "current": "",
                    "price_delta": detail.get("price_delta", ""),
                    "pct_change": detail.get("pct_change", ""),
                }
            )
        return rows