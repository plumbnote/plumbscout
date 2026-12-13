"""Headless diff and scan service for the PlumbScout desktop app."""

import csv
import html as html_lib
import io
import json
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .config import PlumbScoutConfig, config_to_dict  # noqa: F401  (re-exported)
from .extraction import Extractor, ValidationError, parse_html_table
from .retrieval import Retriever, decode_html
from .snapshot import SnapshotHistory, canonical_data, decimal_str


_STATUS_RANK = {"changed": 0, "added": 1, "removed": 2}

#: A scan that loses more than this share of the previously known products is treated as a
#: broken extraction (changed layout, partial page, wrong catalogue), not as real removals.
MASS_REMOVAL_FRACTION = 0.5
# Below this many known products "most prices changed" is a normal update, not a sign of a shifted column.
MASS_PRICE_CHANGE_MIN_KNOWN = 5


class SuspectExtractionError(ValidationError):
    """The page parsed, but the result is too different from history to be trusted."""


def is_currency_field(name: str) -> bool:
    return name == "currency" or name.endswith("_currency")


def _record_map(records: List[Dict[str, Any]], price_fields: Iterable[str] = ()) -> Dict[str, Dict[str, Any]]:
    """Index records by unique_key using canonical data. Last duplicate wins."""
    indexed: Dict[str, Dict[str, Any]] = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        # Older versions kept line breaks inside cells; the same product must keep the same key.
        key = " ".join(str(record.get("unique_key") or "").split())
        if not key:
            continue
        indexed[key] = canonical_data(record.get("data"), price_fields)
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
        # Exact Decimal arithmetic, rounded half-up to 2 places; a float only at the JSON boundary.
        percent = float((delta / prev_dec * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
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
    previous_map = _record_map(previous_records, price_field_set)
    current_map = _record_map(current_records, price_field_set)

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
        # 24.00 EUR -> 24.00 USD is not "0% change": never do arithmetic across currencies.
        currency_changed = any(
            is_currency_field(name) and previous_data.get(name) and current_data.get(name) for name in field_names
        )
        price_missing: List[str] = []
        for field_name in field_names:
            if field_name not in price_field_set:
                continue
            if current_data.get(field_name) is None and previous_data.get(field_name) is not None:
                price_missing.append(field_name)
            if currency_changed or field_name not in previous_data or field_name not in current_data:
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
            "currency_changed": currency_changed,
            "price_missing": price_missing,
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


def _money(value: Any) -> str:
    """Show a stored price with at least two decimals (21.8 -> 21.80); other values unchanged."""
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return str(value)
    if not amount.is_finite():
        return str(value)
    return f"{amount:.2f}" if amount == amount.quantize(Decimal("0.01")) else format(amount, "f")


def export_diff_text(diff_result: Dict[str, Any], price_fields: Optional[Iterable[str]] = None) -> str:
    """Render a diff as a plain-text summary a buyer can read without opening a file."""
    prices = set(price_fields or [])
    counts = diff_result.get("counts") or {}
    lines = [
        f"{counts.get('changed', 0)} changed, {counts.get('added', 0)} added, "
        f"{counts.get('removed', 0)} removed, {counts.get('unchanged', 0)} unchanged "
        f"({counts.get('total', 0)} products in this scan)"
    ]

    def show(name: str, value: Any) -> str:
        if value is None:
            return "(missing)"
        return _money(value) if name in prices else str(value)

    rows = diff_result.get("rows") or []
    width = max((len(str(row.get("unique_key", ""))) for row in rows), default=0)
    for row in rows:
        status = str(row.get("status", ""))
        previous, current = row.get("previous_data") or {}, row.get("current_data") or {}
        if status == "changed":
            parts = []
            for name in row.get("changed_fields") or []:
                part = f"{name} {show(name, previous.get(name))} -> {show(name, current.get(name))}"
                delta = (row.get("price_deltas") or {}).get(name)
                if delta:
                    amount = Decimal(delta["delta"])
                    part += f" ({'+' if amount > 0 else ''}{_money(amount)}"
                    if delta.get("percent") is not None:
                        part += f", {delta['percent']:+.2f}%"
                    part += ")"
                parts.append(part)
            detail = "; ".join(parts)
        else:
            data = current if status == "added" else previous
            detail = ", ".join(f"{name}={show(name, value)}" for name, value in sorted(data.items()))
        lines.append(f"  {status.upper():<8} {str(row.get('unique_key', '')):<{width}}  {detail}")
    for warning in diff_result.get("extraction_warnings") or []:
        lines.append(f"  WARNING  {warning}")
    return "\n".join(lines) + "\n"


_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()<>#+!|~])")


def _md_escape(value: Any) -> str:
    """Scraped text as inert Markdown: no links, images, HTML, emphasis or broken table cells."""
    text = str(value if value is not None else "")
    text = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    # GitHub-flavoured Markdown links bare http(s):// and www. text; break both with a zero-width space.
    text = re.sub(r"(?i)://|\bwww(?=\.)", lambda m: ":​//" if m.group(0) == "://" else m.group(0) + "​", text)
    return _MD_SPECIAL.sub(r"\\\1", text)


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
            f"| {_md_escape(prev_str)} "
            f"| {_md_escape(curr_str)} "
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


def export_diff_junit(diff_result: Dict[str, Any], alerts: Iterable[Any] = ()) -> str:
    """JUnit XML for CI dashboards: one test case per alert rule that fired (a failure), or one
    passing case when none did, plus one passing case per added, changed or removed product."""
    counts = diff_result.get("counts") or {}
    def attr(value: Any) -> str:  # XML 1.0 forbids most control characters, even escaped
        return html_lib.escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value)), quote=True)

    cases = [
        f'  <testcase classname="plumbscout.alerts" name="{attr(a.rule)}">'
        f'<failure type="{attr(a.severity)}" message="{attr(a.message)}">{attr(a.message)}</failure></testcase>'
        for a in alerts
    ] or ['  <testcase classname="plumbscout.alerts" name="no alert rule fired"/>']
    failures = len(cases) if "<failure" in cases[0] else 0
    for row in diff_result.get("rows") or []:
        cases.append(f'  <testcase classname="plumbscout.{attr(row.get("status", ""))}" '
                     f'name="{attr(row.get("unique_key", ""))}"/>')
    summary = (f"added {counts.get('added', 0)}, changed {counts.get('changed', 0)}, "
               f"removed {counts.get('removed', 0)}, unchanged {counts.get('unchanged', 0)}")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<testsuites name="PlumbScout" tests="{len(cases)}" failures="{failures}">\n'
        f'<testsuite name="PlumbScout price changes" tests="{len(cases)}" failures="{failures}" errors="0">\n'
        f'  <properties><property name="summary" value="{attr(summary)}"/></properties>\n'
        + "\n".join(cases) + "\n</testsuite>\n</testsuites>\n"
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
    return _extract(html, config)[0]


def _extract(html: str, config: PlumbScoutConfig) -> "tuple[List[Dict[str, Any]], List[str], List[str]]":
    extractor = Extractor(config.extraction)
    extracted = extractor.extract_table(html)
    records: List[Dict[str, Any]] = []
    for record in extracted:
        unique_key = record.get("_unique_key", "")
        data: Dict[str, Any] = {}
        for key, value in record.items():
            if str(key).startswith("_"):
                continue
            if isinstance(value, Decimal):
                value = decimal_str(value)
            data[key] = value
        records.append({"unique_key": unique_key, "data": data})
    return records, extractor.warnings, extractor.unreadable


def csv_as_html_table(text: str) -> str:
    """A CSV price list as one HTML table, so the same extractor reads .csv and .html."""
    rows = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    body = "".join("<tr>" + "".join(f"<td>{html_lib.escape(cell)}</td>" for cell in row) + "</tr>\n"
                   for row in rows if row)
    return f"<table>\n{body}</table>"


def read_source(source: str, config: PlumbScoutConfig, offline: bool = False, refresh: bool = False,
                warnings: Optional[List[str]] = None) -> "tuple[str, bool]":
    """Return ``(html, from_cache)`` for a local file path or an allowlisted http(s) URL.

    A guessed file encoding is appended to ``warnings`` when a list is given.
    """
    if source.startswith("http://") or source.startswith("https://"):
        retriever = Retriever(config.retrieval)
        return retriever.fetch(source, offline=offline, refresh=refresh), retriever.last_from_cache
    path = Path(source)
    if not path.is_file():
        raise FileNotFoundError(f"Source file not found: {source}")
    try:
        text, warning = decode_html(path.read_bytes())
    except OSError as exc:
        raise FileNotFoundError(f"Source file not found: {source}") from exc
    if warning and warnings is not None:
        warnings.append(f"{source}: {warning}")
    if path.suffix.lower() == ".csv":
        text = csv_as_html_table(text)
    return text, False


def run_scan_workflow(
    source: str,
    config: PlumbScoutConfig,
    offline: bool = False,
    refresh: bool = False,
    save: bool = True,
    allow_mass_removal: bool = False,
) -> Dict[str, Any]:
    """Fetch or read a source, diff it against the latest snapshot, and optionally save.

    Any failure (unreachable page, empty page, changed layout) raises before the
    history is touched, so a broken scan is never recorded as "products removed".
    With ``save=False`` the caller can store the result later with :func:`save_scan`.
    """
    read_warnings: List[str] = []
    html, from_cache = read_source(source, config, offline=offline, refresh=refresh, warnings=read_warnings)
    records, warnings, unreadable = _extract(html, config)
    warnings = read_warnings + warnings
    skipped_count = len(unreadable)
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
    # Stable section headings are normal. More skipped rows than last time means rows that
    # used to parse no longer do: that travels with the diff, so a removal is never
    # reported without saying the product may simply be unreadable.
    before = latest.get("skipped_rows", 0) if isinstance(latest, dict) else skipped_count
    diff_result["extraction_warnings"] = unreadable if skipped_count > before else []
    removed = diff_result["counts"]["removed"]
    known = len(_record_map(previous_records))
    if known and not allow_mass_removal and removed > known * MASS_REMOVAL_FRACTION:
        raise SuspectExtractionError(
            "catalogue", str(removed),
            f"{removed} of {known} known products are missing from this scan. That usually means the "
            f"page layout or column mapping changed, the page loaded partially, or this is a different "
            f"catalogue (use a separate history_dir per supplier). Nothing was saved. "
            f"If the products really were removed, re-run with mass removal allowed (--allow-mass-removal).",
        )
    # A column mapping that slid onto another numeric column changes every price at once.
    repriced = sum(1 for row in diff_result["rows"] if row.get("price_deltas"))
    if known >= MASS_PRICE_CHANGE_MIN_KNOWN and repriced > known * MASS_REMOVAL_FRACTION:
        diff_result["mass_price_change"] = {"changed": repriced, "known": known}
    result = {
        "source": source,
        "from_cache": from_cache,
        "warnings": warnings,
        "records": records,
        "skipped_rows": skipped_count,
        "diff": diff_result,
        "snapshot_id": None,
        "previous_snapshot_id": previous_snapshot_id,
        "previous_skipped_rows": latest.get("skipped_rows", 0) if isinstance(latest, dict) else None,
        "saved": False,
        "unchanged": False,
    }
    if save:
        save_scan(result, config)
    return result


def is_unchanged(result: Dict[str, Any]) -> bool:
    """True when a scan from :func:`run_scan_workflow` matches the latest snapshot exactly."""
    counts = result["diff"].get("counts") or {}
    return (
        result["previous_snapshot_id"] is not None
        and not any(counts.get(k) for k in ("added", "changed", "removed"))
        and result["previous_skipped_rows"] == result["skipped_rows"]
    )


def save_scan(result: Dict[str, Any], config: PlumbScoutConfig) -> Optional[str]:
    """Store a scan from :func:`run_scan_workflow` and prune old snapshots.

    A scan identical to the latest snapshot is not stored again (``result["unchanged"]``
    becomes True and ``snapshot_id`` is the existing one), so history grows only with changes.
    A ``snapshot_id`` already set in ``result`` becomes the new snapshot's id.
    """
    history = SnapshotHistory(config.snapshot)
    if is_unchanged(result):
        result.update(snapshot_id=result["previous_snapshot_id"], unchanged=True, saved=False)
    else:
        snap_id = history.save_snapshot(result["records"], skipped_rows=result["skipped_rows"],
                                         snap_id=result["snapshot_id"])
        result.update(snapshot_id=snap_id, saved=True)
    history.prune(config.snapshot.keep_snapshots)
    return result["snapshot_id"]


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
