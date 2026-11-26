"""Headless diff and scan service for the PlumbScout desktop app."""

import csv
import html as html_lib
import io
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .config import PlumbScoutConfig
from .extraction import Extractor, parse_html_table
from .retrieval import Retriever
from .snapshot import SnapshotHistory, _canonical


_STATUS_RANK = {"changed": 0, "added": 1, "removed": 2}


def _record_map(records: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Index records by unique_key using canonical data. Last duplicate wins."""
    indexed: Dict[str, Dict[str, Any]] = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        key = record.get("unique_key", "")
        if not key:
            continue
        data = record.get("data") or {}
        if not isinstance(data, dict):
            data = {}
        canonical = _canonical(data)
        indexed[str(key)] = canonical if isinstance(canonical, dict) else {}
    return indexed


def _changed_field_names(previous_data: Dict[str, Any], current_data: Dict[str, Any]) -> List[str]:
    keys = set(previous_data) | set(current_data)
    changed = [
        key for key in keys
        if (key in previous_data) != (key in current_data)
        or previous_data.get(key) != current_data.get(key)
    ]
    return sorted(changed)


def _price_delta(previous: Any, current: Any) -> Optional[Dict[str, Any]]:
    try:
        prev_dec = Decimal(str(previous))
        curr_dec = Decimal(str(current))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if not prev_dec.is_finite() or not curr_dec.is_finite():
        return None
    delta = curr_dec - prev_dec
    if prev_dec == 0:
        percent: Optional[float] = None
    else:
        percent = round(float((curr_dec - prev_dec) / prev_dec * 100), 2)
    return {
        "previous": str(previous),
        "current": str(current),
        "delta": str(delta),
        "percent": percent,
    }


def compute_detailed_diff(
    current_records: List[Dict[str, Any]],
    previous_records: List[Dict[str, Any]],
    price_fields: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Compare two record lists and return a deterministic row-level diff.

    ``current_records`` and ``previous_records`` are lists of
    ``{unique_key, data}``. Decimal values are compared through
    ``snapshot._canonical``.
    """
    price_field_set = set(price_fields or [])
    previous_map = _record_map(previous_records)
    current_map = _record_map(current_records)

    added = sorted(key for key in current_map if key not in previous_map)
    removed = sorted(key for key in previous_map if key not in current_map)
    changed = sorted(
        key for key in current_map
        if key in previous_map and current_map[key] != previous_map[key]
    )
    unchanged = sum(
        1 for key in current_map
        if key in previous_map and current_map[key] == previous_map[key]
    )

    rows: List[Dict[str, Any]] = []
    for key in changed:
        previous_data = previous_map[key]
        current_data = current_map[key]
        field_names = _changed_field_names(previous_data, current_data)
        price_deltas: Dict[str, Dict[str, Any]] = {}
        for field_name in field_names:
            if field_name not in price_field_set:
                continue
            if field_name not in previous_data or field_name not in current_data:
                continue
            delta = _price_delta(previous_data[field_name], current_data[field_name])
            if delta is not None:
                price_deltas[field_name] = delta
        rows.append({
            "status": "changed",
            "unique_key": key,
            "previous_data": previous_data,
            "current_data": current_data,
            "changed_fields": field_names,
            "price_deltas": price_deltas,
        })
    for key in added:
        rows.append({
            "status": "added",
            "unique_key": key,
            "previous_data": {},
            "current_data": current_map[key],
            "changed_fields": sorted(current_map[key].keys()),
            "price_deltas": {},
        })
    for key in removed:
        rows.append({
            "status": "removed",
            "unique_key": key,
            "previous_data": previous_map[key],
            "current_data": {},
            "changed_fields": sorted(previous_map[key].keys()),
            "price_deltas": {},
        })

    rows.sort(key=lambda row: (_STATUS_RANK[row["status"]], row["unique_key"]))
    return {
        "rows": rows,
        "counts": {
            "added": len(added),
            "changed": len(changed),
            "removed": len(removed),
            "unchanged": unchanged,
            "total": len(current_records),
        },
        "added": added,
        "changed": changed,
        "removed": removed,
    }


def export_diff_json(diff_result: Dict[str, Any]) -> str:
    """Serialize a diff result as deterministic indented JSON."""
    return json.dumps(diff_result, indent=2)


def _format_price_column(price_deltas: Dict[str, Dict[str, Any]], key: str) -> str:
    if not price_deltas:
        return ""
    items = sorted(price_deltas.items())
    if len(items) == 1:
        value = items[0][1].get(key)
        if value is None:
            return ""
        return str(value)
    payload = {name: info.get(key) for name, info in items}
    return json.dumps(payload, sort_keys=True)


def _sanitize_csv_cell(value: str) -> str:
    """Neutralize spreadsheet formula injection for scraped/text CSV cells."""
    if value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def export_diff_csv(diff_result: Dict[str, Any]) -> str:
    """Serialize diff rows as CSV.

    Header: status,unique_key,changed_fields,previous_json,current_json,price_delta,price_percent
    """
    fieldnames = [
        "status",
        "unique_key",
        "changed_fields",
        "previous_json",
        "current_json",
        "price_delta",
        "price_percent",
    ]
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    for row in diff_result.get("rows", []):
        deltas = row.get("price_deltas") or {}
        writer.writerow({
            "status": row.get("status", ""),
            "unique_key": _sanitize_csv_cell(str(row.get("unique_key", ""))),
            "changed_fields": _sanitize_csv_cell("|".join(row.get("changed_fields") or [])),
            "previous_json": _sanitize_csv_cell(json.dumps(row.get("previous_data") or {}, sort_keys=True)),
            "current_json": _sanitize_csv_cell(json.dumps(row.get("current_data") or {}, sort_keys=True)),
            "price_delta": _format_price_column(deltas, "delta"),
            "price_percent": _format_price_column(deltas, "percent"),
        })
    return output.getvalue()


def _md_escape(value: Any) -> str:
    text = str(value if value is not None else "")
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\r\n", " ").replace("\n", " ")


def export_diff_markdown(
    diff_result: Dict[str, Any],
    title: str = "PlumbScout Change Report",
) -> str:
    """Serialize a diff result as a deterministic GitHub-Flavored Markdown report."""
    counts = diff_result.get("counts") or {}
    rows = diff_result.get("rows") or []
    lines = [
        f"# {_md_escape(title)}",
        "",
        "| Added | Changed | Removed | Unchanged | Total |",
        "| ---: | ---: | ---: | ---: | ---: |",
        f"| {counts.get('added', 0)} | {counts.get('changed', 0)} | "
        f"{counts.get('removed', 0)} | {counts.get('unchanged', 0)} | {counts.get('total', 0)} |",
        "",
    ]
    if not rows:
        lines.append("_No changes detected._")
        return "\n".join(lines) + "\n"

    lines.extend([
        "| Status | Unique Key | Changed Fields | Previous | Current | Price Delta | % Change |",
        "| --- | --- | --- | --- | --- | ---: | ---: |",
    ])
    for row in rows:
        deltas = row.get("price_deltas") or {}
        prev_str = json.dumps(row.get("previous_data") or {}, sort_keys=True)
        curr_str = json.dumps(row.get("current_data") or {}, sort_keys=True)
        changed_str = ", ".join(row.get("changed_fields") or [])
        lines.append(
            f"| {_md_escape(str(row.get('status', '')).capitalize())} "
            f"| {_md_escape(row.get('unique_key', ''))} "
            f"| {_md_escape(changed_str)} "
            f"| `{_md_escape(prev_str)}` "
            f"| `{_md_escape(curr_str)}` "
            f"| {_md_escape(_format_price_column(deltas, 'delta'))} "
            f"| {_md_escape(_format_price_column(deltas, 'percent'))} |"
        )
    return "\n".join(lines) + "\n"


def export_diff_html(
    diff_result: Dict[str, Any],
    title: str = "PlumbScout Change Report",
) -> str:
    """Serialize a diff result as a self-contained, XSS-escaped HTML5 change report."""
    counts = diff_result.get("counts") or {}
    rows = diff_result.get("rows") or []
    safe_title = html_lib.escape(str(title), quote=True)

    body_rows: List[str] = []
    for row in rows:
        status_raw = str(row.get("status", "")).lower()
        status_class = status_raw if status_raw in ("added", "changed", "removed") else "other"
        deltas = row.get("price_deltas") or {}
        prev_str = json.dumps(row.get("previous_data") or {}, sort_keys=True)
        curr_str = json.dumps(row.get("current_data") or {}, sort_keys=True)
        changed_str = ", ".join(row.get("changed_fields") or [])
        body_rows.append(
            f"<tr class='status-{status_class}'>"
            f"<td><span class='badge badge-{status_class}'>{html_lib.escape(status_raw.capitalize())}</span></td>"
            f"<td>{html_lib.escape(str(row.get('unique_key', '')))}</td>"
            f"<td>{html_lib.escape(changed_str)}</td>"
            f"<td><code>{html_lib.escape(prev_str)}</code></td>"
            f"<td><code>{html_lib.escape(curr_str)}</code></td>"
            f"<td class='num'>{html_lib.escape(_format_price_column(deltas, 'delta'))}</td>"
            f"<td class='num'>{html_lib.escape(_format_price_column(deltas, 'percent'))}</td>"
            f"</tr>"
        )

    table_html = (
        "<table><thead><tr>"
        "<th>Status</th><th>Unique Key</th><th>Changed Fields</th>"
        "<th>Previous</th><th>Current</th><th>Price Delta</th><th>% Change</th>"
        "</tr></thead><tbody>"
        + "".join(body_rows)
        + "</tbody></table>"
        if body_rows
        else "<p class='empty'>No changes detected.</p>"
    )

    return (
        "<!DOCTYPE html>\n"
        "<html lang=\"en\">\n"
        "<head>\n"
        "<meta charset=\"utf-8\">\n"
        f"<title>{safe_title}</title>\n"
        "<style>\n"
        "body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:24px;color:#1f242b;background:#f8f9fb;}\n"
        "h1{margin:0 0 16px;font-size:22px;}\n"
        ".kpis{display:flex;gap:12px;margin-bottom:20px;flex-wrap:wrap;}\n"
        ".kpi{background:#fff;border:1px solid #d5dae0;border-radius:6px;padding:10px 16px;min-width:100px;}\n"
        ".kpi b{display:block;font-size:18px;margin-top:2px;}\n"
        ".kpi-added b{color:#16A34A;}.kpi-changed b{color:#D97706;}.kpi-removed b{color:#DC2626;}\n"
        "table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #d5dae0;}\n"
        "th,td{padding:8px 10px;border-bottom:1px solid #e2e6ec;text-align:left;vertical-align:top;}\n"
        "th{background:#eef1f5;font-size:12px;text-transform:uppercase;}\n"
        "td.num{text-align:right;font-variant-numeric:tabular-nums;}\n"
        "code{font-family:Consolas,monospace;font-size:12px;}\n"
        ".badge{display:inline-block;padding:2px 8px;border-radius:10px;font-size:12px;font-weight:600;color:#fff;}\n"
        ".badge-added{background:#16A34A;}.badge-changed{background:#D97706;}.badge-removed{background:#DC2626;}\n"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        f"<h1>{safe_title}</h1>\n"
        "<div class=\"kpis\">"
        f"<div class=\"kpi kpi-added\">Added<b>{int(counts.get('added', 0))}</b></div>"
        f"<div class=\"kpi kpi-changed\">Changed<b>{int(counts.get('changed', 0))}</b></div>"
        f"<div class=\"kpi kpi-removed\">Removed<b>{int(counts.get('removed', 0))}</b></div>"
        f"<div class=\"kpi\">Unchanged<b>{int(counts.get('unchanged', 0))}</b></div>"
        f"<div class=\"kpi\">Total<b>{int(counts.get('total', 0))}</b></div>"
        "</div>\n"
        f"{table_html}\n"
        "</body>\n"
        "</html>\n"
    )


def preview_html_table(html: str) -> Dict[str, Any]:
    """Parse an HTML table for the desktop preview pane."""
    rows = parse_html_table(html)
    return {
        "rows": rows,
        "row_count": len(rows),
        "col_count": max((len(row) for row in rows), default=0),
    }


def extract_for_snapshot(html: str, config: PlumbScoutConfig) -> List[Dict[str, Any]]:
    """Extract catalogue rows into snapshot records.

    Internal ``_`` keys are stripped. Decimal values are normalised to strings.
    """
    extracted = Extractor(config.extraction).extract_table(html)
    records: List[Dict[str, Any]] = []
    for record in extracted:
        unique_key = record.get("_unique_key", "")
        data: Dict[str, Any] = {}
        for key, value in record.items():
            if str(key).startswith("_"):
                continue
            if isinstance(value, Decimal):
                value = str(value.normalize())
            data[key] = value
        records.append({"unique_key": unique_key, "data": data})
    return records


def run_scan_workflow(
    source: str,
    config: PlumbScoutConfig,
    offline: bool = False,
    refresh: bool = False,
    save: bool = True,
) -> Dict[str, Any]:
    """Fetch or read a source, diff it against the latest snapshot, and optionally save."""
    if source.startswith("http://") or source.startswith("https://"):
        html = Retriever(config.retrieval).fetch(source, offline=offline, refresh=refresh)
    else:
        path = Path(source)
        if not path.is_file():
            raise FileNotFoundError(f"Source file not found: {source}")
        try:
            html = path.read_text(encoding="utf-8")
        except UnicodeError as exc:
            raise ValueError(f"Source file is not valid text: {source}") from exc
        except OSError as exc:
            raise FileNotFoundError(f"Source file not found: {source}") from exc

    records = extract_for_snapshot(html, config)
    history = SnapshotHistory(config.snapshot)
    latest = history.latest_snapshot()
    previous_records: List[Dict[str, Any]] = []
    previous_snapshot_id = None
    if isinstance(latest, dict):
        previous_snapshot_id = latest.get("id")
        stored = latest.get("records") or []
        if isinstance(stored, list):
            previous_records = stored

    diff_result = compute_detailed_diff(
        records,
        previous_records,
        price_fields=config.extraction.price_fields,
    )
    snapshot_id = None
    if save:
        snapshot_id = history.save_snapshot(records)
    return {
        "source": source,
        "records": records,
        "diff": diff_result,
        "snapshot_id": snapshot_id,
        "previous_snapshot_id": previous_snapshot_id,
        "saved": save,
    }


def compare_snapshots_by_id(
    history: SnapshotHistory,
    current_id: str,
    previous_id: str,
    price_fields: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Load two stored snapshots and return their detailed diff."""
    current = history.load_snapshot(current_id)
    previous = history.load_snapshot(previous_id)
    if not isinstance(current, dict) or "records" not in current:
        raise ValueError(f"Snapshot not found: {current_id}")
    if not isinstance(previous, dict) or "records" not in previous:
        raise ValueError(f"Snapshot not found: {previous_id}")
    current_records = current.get("records") or []
    previous_records = previous.get("records") or []
    if not isinstance(current_records, list) or not isinstance(previous_records, list):
        raise ValueError("Snapshot records must be a list")
    return compute_detailed_diff(current_records, previous_records, price_fields=price_fields)


def config_to_dict(config: PlumbScoutConfig) -> Dict[str, Any]:
    """Flatten a config into a JSON-serializable dict accepted by ``from_dict``."""
    cache_dir = config.retrieval.cache_dir
    return {
        "schema": dict(config.extraction.schema),
        "required_fields": sorted(config.extraction.required_fields),
        "price_fields": sorted(config.extraction.price_fields),
        "unique_key_fields": sorted(config.extraction.unique_key_fields),
        "column_indexes": dict(config.extraction.column_indexes),
        "allowlist": sorted(config.retrieval.allowlist),
        "max_redirects": config.retrieval.max_redirects,
        "pacing_delay": config.retrieval.pacing_delay,
        "cache_dir": None if cache_dir is None else str(cache_dir),
        "history_dir": str(config.snapshot.history_dir),
        "export_formats": sorted(config.snapshot.export_formats),
        "deterministic_reporting": config.snapshot.deterministic_reporting,
    }
