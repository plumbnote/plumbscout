"""Command-line interface for PlumbScout."""

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from . import __version__
from .alerts import AlertRules, evaluate_diff_alerts
from .config import PlumbScoutConfig, ConfigValidationError
from .diff_service import compute_detailed_diff
from .extraction import Extractor, ValidationError
from .retrieval import Retriever, RetrievalError
from .snapshot import SnapshotHistory, save_snapshot, latest_snapshot, compare_records, build_added_changed_removed_report


DEFAULT_CONFIG = {
    "schema": {"sku": "str", "price": "decimal"},
    "required_fields": ["sku", "price"],
    "price_fields": ["price"],
    "unique_key_fields": ["sku"],
    "column_indexes": {},
    "allowlist": [],
    "max_redirects": 5,
    "pacing_delay": 1.0,
    "cache_dir": Path(".cache"),
    "history_dir": Path(".history"),
    "export_formats": ["json", "csv"],
    "deterministic_reporting": True,
}


def _fail(message: str, code: int = 2) -> int:
    print(message, file=sys.stderr)
    return code


def _cmd_init(args) -> int:
    """Print a flat, loader-compatible configuration JSON."""
    cfg = PlumbScoutConfig.from_dict(dict(DEFAULT_CONFIG))
    flat = {
        "schema": cfg.extraction.schema,
        "required_fields": sorted(cfg.extraction.required_fields),
        "price_fields": sorted(cfg.extraction.price_fields),
        "unique_key_fields": sorted(cfg.extraction.unique_key_fields),
        "column_indexes": cfg.extraction.column_indexes,
        "allowlist": sorted(cfg.retrieval.allowlist),
        "max_redirects": cfg.retrieval.max_redirects,
        "pacing_delay": cfg.retrieval.pacing_delay,
        "cache_dir": str(cfg.retrieval.cache_dir) if cfg.retrieval.cache_dir else "",
        "history_dir": str(cfg.snapshot.history_dir),
        "export_formats": sorted(cfg.snapshot.export_formats),
        "deterministic_reporting": cfg.snapshot.deterministic_reporting,
    }
    print(json.dumps(flat, indent=2))
    return 0


def _render_default_config() -> str:
    """Return the `plumbscout init` config JSON as a string."""
    from contextlib import redirect_stdout
    from io import StringIO

    buf = StringIO()
    with redirect_stdout(buf):
        _cmd_init(None)
    return buf.getvalue()


def _cmd_extract(args) -> int:
    if not args.fixture.exists():
        return _fail(f"Error: fixture file not found: {args.fixture}")
    try:
        data = json.loads(args.fixture.read_text(encoding="utf-8"))
        cfg = PlumbScoutConfig.from_dict(data)
        extractor = Extractor(cfg.extraction)
        table_html = data.get("table", "")
        if not table_html:
            return _fail("Error: no 'table' field in fixture")
        records = extractor.extract_table(table_html)
        # Convert Decimal to canonical string and strip internal keys
        public_records = []
        for rec in records:
            public = {}
            for k, v in rec.items():
                if k.startswith('_'):
                    continue
                if isinstance(v, Decimal):
                    v = str(v.normalize())
                public[k] = v
            public_records.append(public)
        print(json.dumps(public_records, indent=2))
        return 0
    except (ValueError, ValidationError, ConfigValidationError, json.JSONDecodeError) as e:
        return _fail(f"Extraction failed: {e}")


def _cmd_compare(args) -> int:
    if not args.fixture.exists():
        return _fail(f"Error: fixture file not found: {args.fixture}")
    try:
        data = json.loads(args.fixture.read_text(encoding="utf-8"))
        cfg = PlumbScoutConfig.from_dict(data)
        extractor = Extractor(cfg.extraction)
        table_html = data.get("table", "")
        if not table_html:
            return _fail("Error: no 'table' field in fixture")
        records = extractor.extract_table(table_html)

        # Determine previous records: prefer latest snapshot unless --previous given
        previous_records = []
        if args.previous:
            prev_path = Path(args.previous)
            if not prev_path.exists():
                return _fail(f"Error: previous snapshot not found: {prev_path}")
            prev_data = json.loads(prev_path.read_text(encoding="utf-8"))
            # Accept either a native snapshot object {id, records} or a plain list
            if isinstance(prev_data, dict) and "records" in prev_data:
                prev_list = prev_data.get("records", [])
            elif isinstance(prev_data, list):
                prev_list = prev_data
            else:
                return _fail("Error: unsupported previous snapshot format "
                             "(expected a list of records or an object with 'records')")
            for rec in prev_list:
                previous_records.append({
                    "unique_key": rec.get("unique_key", ""),
                    "data": {k: (str(v.normalize()) if isinstance(v, Decimal) else v)
                             for k, v in rec.get("data", {}).items()
                             if not k.startswith("_")},
                })
        elif not previous_records:
            history = SnapshotHistory(cfg.snapshot)
            latest = history.latest_snapshot()
            if latest:
                for rec in latest.get("records", []):
                    previous_records.append({
                        "unique_key": rec.get("unique_key", ""),
                        "data": {k: (str(v.normalize()) if isinstance(v, Decimal) else v)
                                 for k, v in rec.get("data", {}).items()
                                 if not k.startswith("_")},
                    })

        report = compare_records(
            [{"unique_key": r.get("_unique_key", ""), "data": {k: v for k, v in r.items() if k != "_unique_key"}}
             for r in records],
            previous_records,
        )
        print(json.dumps(report, indent=2))
        return 0
    except (ValueError, ValidationError, ConfigValidationError, json.JSONDecodeError) as e:
        return _fail(f"Comparison failed: {e}")


def _cmd_history(args) -> int:
    cfg = PlumbScoutConfig.from_dict(dict(DEFAULT_CONFIG))
    if args.config:
        cfg = _load_config_from_file(Path(args.config))
    history = SnapshotHistory(cfg.snapshot)
    if args.json:
        print(history.export_json())
        return 0
    if args.csv:
        print(history.export_csv())
        return 0
    entries = history.list_snapshots()
    print(json.dumps(entries, indent=2))
    return 0


def _cmd_cache(args) -> int:
    cfg = PlumbScoutConfig.from_dict(dict(DEFAULT_CONFIG))
    retriever = Retriever(cfg.retrieval)
    if args.clear:
        retriever.clear_cache()
        print("Cache cleared.")
    return 0


def _cmd_scan(args) -> int:
    """Scan local HTML or URL, compare against latest snapshot, persist new snapshot, export report."""
    if args.config:
        cfg = _load_config_from_file(args.config)
    else:
        cfg = PlumbScoutConfig.from_dict(dict(DEFAULT_CONFIG))

    source = args.source
    if source.startswith("http://") or source.startswith("https://"):
        retriever = Retriever(cfg.retrieval)
        try:
            html = retriever.fetch(source, offline=args.offline, refresh=args.refresh)
        except RetrievalError as e:
            return _fail(f"Failed to fetch {source}: {e}")
    else:
        source_path = Path(source)
        if not source_path.is_file():
            return _fail(f"Source file not found: {source}")
        html = source_path.read_text(encoding="utf-8")

    extractor = Extractor(cfg.extraction)
    records = extractor.extract_table(html)

    records_for_snapshot = []
    for rec in records:
        unique_key = rec.get("_unique_key", "")
        if not unique_key:
            return _fail("Extraction failed: no unique key")
        # Strip internal key from stored data
        records_for_snapshot.append({
            "unique_key": unique_key,
            "data": {k: (str(v.normalize()) if isinstance(v, Decimal) else v)
                     for k, v in rec.items() if not k.startswith("_")},
        })

    history = SnapshotHistory(cfg.snapshot)
    latest = latest_snapshot(cfg.snapshot)
    if latest and latest.get("records"):
        report = compare_records(records_for_snapshot, latest.get("records", []))
        print("Change report:", json.dumps(report))
    else:
        print("No previous snapshot found - this is the first snapshot.")

    new_id = save_snapshot(records_for_snapshot, cfg.snapshot)
    print(f"Saved new snapshot with ID {new_id}")

    previous = (latest or {}).get("records") or []
    detailed = compute_detailed_diff(
        records_for_snapshot, previous, price_fields=cfg.extraction.price_fields
    )
    if args.report:
        from .scheduler import write_report

        written = write_report(detailed, args.report)
        print(f"Wrote report to {written}")

    violations = evaluate_diff_alerts(detailed, _alert_rules_from_args(args)) if previous else []
    for v in violations:
        print(f"ALERT [{v.severity}] {v.message}", file=sys.stderr)
    if violations and args.fail_on_alert:
        return 1
    return 0


def _alert_rules_from_args(args) -> AlertRules:
    """Build AlertRules from the config's optional "alerts" block plus CLI overrides."""
    data = {}
    config_path = getattr(args, "config", None)
    if config_path:
        try:
            raw = json.loads(Path(config_path).read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("alerts"), dict):
                data = dict(raw["alerts"])
        except (OSError, json.JSONDecodeError):
            data = {}
    for attr, key in (
        ("max_rise", "max_price_increase_pct"),
        ("max_drop", "max_price_decrease_pct"),
        ("max_removed", "max_removed_count"),
        ("max_added", "max_added_count"),
    ):
        value = getattr(args, attr, None)
        if value is not None:
            data[key] = value if value > 0 else None
    return AlertRules.from_dict(data)


def _cmd_watch(args) -> int:
    """Re-scan a source on an interval, alerting and notifying on changes."""
    from .scheduler import parse_interval, run_watch, validate_webhook_url

    try:
        interval = parse_interval(args.every)
        webhook = validate_webhook_url(args.webhook) if args.webhook else None
    except ValueError as e:
        return _fail(f"Error: {e}")
    if args.max_runs is not None and args.max_runs < 1:
        return _fail("Error: --max-runs must be >= 1")

    if args.config:
        cfg = _load_config_from_file(args.config)
    else:
        cfg = PlumbScoutConfig.from_dict(dict(DEFAULT_CONFIG))
    rules = _alert_rules_from_args(args)
    total_alerts = 0

    def _on_run(run) -> None:
        nonlocal total_alerts
        if not run.ok:
            print(f"[{run.started_at}] run {run.run}: scan failed: {run.error}", file=sys.stderr, flush=True)
            return
        counts = run.diff.get("counts", {})
        print(
            f"[{run.started_at}] run {run.run}: added={counts.get('added', 0)} "
            f"changed={counts.get('changed', 0)} removed={counts.get('removed', 0)} "
            f"alerts={len(run.alerts)}" + (" (webhook sent)" if run.notified else ""),
            flush=True,
        )
        for v in run.alerts:
            print(f"  ALERT [{v.severity}] {v.message}", flush=True)
        if run.error:
            print(f"  warning: {run.error}", file=sys.stderr, flush=True)
        total_alerts += len(run.alerts)

    runs_label = f"{args.max_runs} run(s)" if args.max_runs else "until Ctrl+C"
    print(f"Watching {args.source} every {args.every} ({runs_label}).", flush=True)
    try:
        run_watch(
            args.source,
            cfg,
            rules,
            interval=interval,
            max_runs=args.max_runs,
            on_run=_on_run,
            stop_on_alert=args.fail_on_alert,
            offline=args.offline,
            refresh=args.refresh,
            report_path=args.report,
            webhook_url=webhook,
            notify_on=args.notify_on,
        )
    except KeyboardInterrupt:
        print("Stopped.", flush=True)
    return 1 if (args.fail_on_alert and total_alerts) else 0


def _cmd_templates(args) -> int:
    """List built-in catalogue templates or print one as a ready-to-use config."""
    from .templates import get_template, list_templates

    if args.template_id:
        tmpl = get_template(args.template_id)
        if tmpl is None:
            return _fail(f"Unknown template: {args.template_id}")
        flat = json.loads(_render_default_config())
        flat.update({
            "schema": dict(tmpl.schema),
            "required_fields": sorted(tmpl.required_fields),
            "price_fields": sorted(tmpl.price_fields),
            "unique_key_fields": sorted(tmpl.unique_key_fields),
            "column_indexes": dict(tmpl.column_indexes),
        })
        print(json.dumps(flat, indent=2))
        return 0
    for tmpl in list_templates():
        print(f"{tmpl.id:<18} {tmpl.category:<14} {tmpl.name} - {tmpl.description}")
    return 0


def _cmd_gui(args) -> int:
    """Launch the native PySide6 Qt 6 desktop application."""
    from .gui import main as gui_main
    return gui_main()


def _add_alert_args(parser, stop_text: str = "Exit with status 1 when an alert rule fires") -> None:
    parser.add_argument("--report", type=Path, help="Write the diff report (.json, .csv, .md or .html)")
    parser.add_argument("--max-rise", type=float, help="Alert when a price rises by >= this %% (0 disables)")
    parser.add_argument("--max-drop", type=float, help="Alert when a price drops by >= this %% (0 disables)")
    parser.add_argument("--max-removed", type=int, help="Alert when >= N rows disappear (0 disables)")
    parser.add_argument("--max-added", type=int, help="Alert when >= N rows appear (0 disables)")
    parser.add_argument("--fail-on-alert", action="store_true", help=stop_text)


def _load_config_from_file(path: Path) -> PlumbScoutConfig:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return PlumbScoutConfig.from_dict(data)
    except ConfigValidationError as e:
        raise SystemExit(f"Configuration error: {e}")
    except json.JSONDecodeError as e:
        raise SystemExit(f"Invalid JSON in {path}: {e}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="plumbscout",
        description="Extract supplier catalogue tables, snapshot them, and catch price changes.",
    )
    parser.add_argument("--version", action="version", version=f"plumbscout {__version__}")
    subparsers = parser.add_subparsers(dest="command")

    init_parser = subparsers.add_parser("init", help="Initialize configuration defaults")
    init_parser.set_defaults(func=_cmd_init)

    extract_parser = subparsers.add_parser("extract", help="Extract records from a catalogue table")
    extract_parser.add_argument("fixture", type=Path, help="Fixture JSON file with 'table' key")
    extract_parser.set_defaults(func=_cmd_extract)

    compare_parser = subparsers.add_parser("compare", help="Compare current vs previous snapshot")
    compare_parser.add_argument("fixture", type=Path, help="Current fixture JSON")
    compare_parser.add_argument("--previous", type=Path, default=None, help="Previous snapshot JSON")
    compare_parser.set_defaults(func=_cmd_compare)

    history_parser = subparsers.add_parser("history", help="Export snapshot history")
    history_parser.add_argument("--json", action="store_true", help="JSON output")
    history_parser.add_argument("--csv", action="store_true", help="CSV output")
    history_parser.add_argument("--config", type=Path, help="Path to configuration JSON file")
    history_parser.set_defaults(func=_cmd_history)

    cache_parser = subparsers.add_parser("cache", help="Manage disk cache for retrievals")
    cache_parser.add_argument("--clear", action="store_true", help="Clear all cached content")
    cache_parser.set_defaults(func=_cmd_cache)

    scan_parser = subparsers.add_parser("scan", help="Scan local HTML or URL and update snapshot history")
    scan_parser.add_argument("source", help="Path to HTML file or URL")
    scan_parser.add_argument("--config", type=Path, help="Path to configuration JSON file")
    scan_parser.add_argument("--offline", action="store_true", help="Use only cached content")
    scan_parser.add_argument("--refresh", action="store_true", help="Bypass cache and fetch fresh content")
    _add_alert_args(scan_parser)
    scan_parser.set_defaults(func=_cmd_scan)

    watch_parser = subparsers.add_parser(
        "watch", help="Re-scan a source on a schedule and alert/notify on price changes"
    )
    watch_parser.add_argument("source", help="Path to HTML file or allowlisted URL")
    watch_parser.add_argument("--config", type=Path, help="Path to configuration JSON file")
    watch_parser.add_argument("--every", default="1h", help="Interval: 30s, 15m, 6h, 1d (default: 1h)")
    watch_parser.add_argument("--max-runs", type=int, default=None, help="Stop after N scans (default: run forever)")
    watch_parser.add_argument("--offline", action="store_true", help="Use only cached content")
    watch_parser.add_argument("--refresh", action="store_true", help="Bypass cache on every run")
    watch_parser.add_argument("--webhook", help="https:// webhook URL (Slack, Discord, or any JSON receiver)")
    watch_parser.add_argument(
        "--notify-on", choices=["alerts", "changes", "always"], default="alerts",
        help="When to call the webhook (default: alerts)",
    )
    _add_alert_args(watch_parser, stop_text="Stop watching and exit 1 when an alert fires")
    watch_parser.set_defaults(func=_cmd_watch)

    templates_parser = subparsers.add_parser(
        "templates", help="List built-in catalogue templates or print one as a config"
    )
    templates_parser.add_argument("template_id", nargs="?", help="Template id to print as config JSON")
    templates_parser.set_defaults(func=_cmd_templates)

    gui_parser = subparsers.add_parser("gui", help="Launch the PlumbScout native Qt 6 desktop app")
    gui_parser.set_defaults(func=_cmd_gui)

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2

    try:
        return args.func(args)
    except (ValidationError, ConfigValidationError, ValueError, OSError) as e:
        return _fail(f"Error: {e}")


def entrypoint() -> int:
    """Entry point for the plumbscout console script."""
    return main()


if __name__ == "__main__":
    raise SystemExit(main())
