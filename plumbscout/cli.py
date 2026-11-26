"""Command-line interface for PlumbScout."""

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

from .config import PlumbScoutConfig, ConfigValidationError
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
        print("No previous snapshot found – this is the first snapshot.")

    new_id = save_snapshot(records_for_snapshot, cfg.snapshot)
    print(f"Saved new snapshot with ID {new_id}")
    return 0


def _cmd_gui(args) -> int:
    """Launch the native PySide6 Qt 6 desktop application."""
    from .gui import main as gui_main
    return gui_main()


def _load_config_from_file(path: Path) -> PlumbScoutConfig:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return PlumbScoutConfig.from_dict(data)
    except ConfigValidationError as e:
        raise SystemExit(f"Configuration error: {e}")
    except json.JSONDecodeError as e:
        raise SystemExit(f"Invalid JSON in {path}: {e}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="plumbscout")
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
    scan_parser.set_defaults(func=_cmd_scan)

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
