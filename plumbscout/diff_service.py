"""Headless diff and scan service for the PlumbScout desktop app."""

import csv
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
