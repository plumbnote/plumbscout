"""Command-line interface for PlumbScout."""

import argparse
import json
import os
import sys
import traceback
from pathlib import Path

from . import __version__, mcp
from .alerts import AlertRules, evaluate_diff_alerts
from .config import PlumbScoutConfig, ConfigValidationError, config_to_dict, legacy_history_candidates, load_config, read_config_json
from .diff_service import (
    compute_detailed_diff,
    export_diff_text,
    extract_for_snapshot,
    read_source,
    run_scan_workflow,
    save_scan,
)
from .extraction import ValidationError
from .retrieval import Retriever, RetrievalError, RetrievalPolicyError, redact_url
from .scheduler import write_report
from .snapshot import SnapshotHistory, copy_history, find_legacy_history, has_snapshots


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
}


# Exit codes shared by the Plumb apps (README, "Exit codes").
EXIT_OK, EXIT_ALERT, EXIT_USAGE, EXIT_RUNTIME, EXIT_INTERRUPTED = 0, 1, 2, 3, 130

# Errors the user can fix with a flag, a config value or an input file: exit 2.
_USER_ERRORS = (ValidationError, ConfigValidationError, RetrievalPolicyError, ValueError,
                FileNotFoundError, IsADirectoryError, NotADirectoryError)


def exit_code_for(exc: BaseException) -> int:
    """2 for usage, config and input errors; 3 for network, I/O and unexpected errors."""
    if isinstance(exc, KeyboardInterrupt):
        return EXIT_INTERRUPTED
    return EXIT_USAGE if isinstance(exc, _USER_ERRORS) else EXIT_RUNTIME


def _fetch_failure(exc: RetrievalError, url: str = "") -> str:
    """One fetch error line; network errors already start with "Failed to fetch <url>:"."""
    message = str(exc)
    if message.startswith("Failed to fetch"):
        return message
    return f"Failed to fetch {url}: {message}" if url else f"Failed to fetch: {message}"


def _fail(message: str, code: int = EXIT_USAGE) -> int:
    """Print one error line with the suite prefix (the same one argparse uses) and return ``code``."""
    print(f"plumbscout: error: {message}", file=sys.stderr)
    return code


def _default_config() -> dict:
    """The flat, loader-compatible configuration that `plumbscout init` prints."""
    return config_to_dict(PlumbScoutConfig.from_dict(dict(DEFAULT_CONFIG)))


def _cmd_init(args) -> int:
    print(json.dumps(_default_config(), indent=2))
    return 0


def _fixture_records(path: Path) -> "tuple[PlumbScoutConfig, list]":
    """Config and ``{unique_key, data}`` records of a fixture JSON with a 'table' key."""
    if not path.exists():
        raise FileNotFoundError(f"fixture file not found: {path}")
    data = read_config_json(path)
    cfg = PlumbScoutConfig.from_dict(data)
    if not data.get("table"):
        raise ValueError("no 'table' field in fixture")
    return cfg, extract_for_snapshot(data["table"], cfg)


def _cmd_extract(args) -> int:
    try:
        _cfg, records = _fixture_records(args.fixture)
    except FileNotFoundError as e:
        return _fail(str(e))
    except (ValueError, ValidationError, ConfigValidationError) as e:
        return _fail(f"Extraction failed: {e}")
    print(json.dumps([r["data"] for r in records], indent=2))
    return 0


def _previous_records(args, cfg: PlumbScoutConfig) -> list:
    """Records of --previous (a snapshot object or a plain list), else of the latest snapshot."""
    if args.previous is None:
        return (SnapshotHistory(cfg.snapshot).latest_snapshot() or {}).get("records", [])
    if not args.previous.exists():
        raise FileNotFoundError(f"previous snapshot not found: {args.previous}")
    data = read_config_json(args.previous)
    records = data.get("records") if isinstance(data, dict) and "records" in data else data
    if not isinstance(records, list):
        raise ValueError("unsupported previous snapshot format "
                         "(expected a list of records or an object with 'records')")
    if not all(isinstance(r, dict) and isinstance(r.get("data", {}), dict) for r in records):
        raise ValueError("previous snapshot records must be objects with 'unique_key' and 'data'")
    return records


def _cmd_compare(args) -> int:
    try:
        cfg, records = _fixture_records(args.fixture)
        previous = [{"unique_key": r.get("unique_key", ""),
                     "data": {k: v for k, v in r.get("data", {}).items() if not k.startswith("_")}}
                    for r in _previous_records(args, cfg)]
    except FileNotFoundError as e:
        return _fail(str(e))
    except (ValueError, ValidationError, ConfigValidationError) as e:
        return _fail(f"Comparison failed: {e}")
    diff = compute_detailed_diff(records, previous, cfg.extraction.price_fields)
    report = {k: diff[k] for k in ("added", "changed", "removed")}
    report["counts"] = {k: diff["counts"][k] for k in ("added", "changed", "removed")}
    print(json.dumps(report, indent=2))
    return 0


def _cmd_history(args) -> int:
    cfg = _config_from_args(args)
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
    if not args.clear:
        return _fail("nothing to do; use 'plumbscout cache --clear [--config F]'")
    cfg = _config_from_args(args)
    if cfg.retrieval.cache_dir is None:
        return _fail(f'{args.config} has no cache_dir; add "cache_dir": ".cache" to use a cache')
    removed = Retriever(cfg.retrieval).clear_cache()
    print(f"Cache cleared ({removed} file(s) removed from {cfg.retrieval.cache_dir}).")
    return 0


def _print_alerts(violations) -> None:
    for v in violations:
        print(f"ALERT [{v.severity}] {v.message}", file=sys.stderr)


def _cmd_scan(args) -> int:
    """Scan local HTML or URL, compare against latest snapshot, persist new snapshot, export report."""
    cfg = _config_from_args(args, scanning=True)
    rules = _alert_rules_from_args(args)
    try:
        # A manual scan reads the live page; the cache is only for --offline.
        result = run_scan_workflow(
            args.source, cfg, offline=args.offline, refresh=not args.offline, save=False,
            allow_mass_removal=args.allow_mass_removal,
        )
    except RetrievalError as e:
        return _fail(_fetch_failure(e, redact_url(args.source)), exit_code_for(e))
    except FileNotFoundError as e:
        return _fail(str(e))

    # Report and alerts come before the snapshot is saved and before anything is printed: if
    # either fails, the change is still unsaved and the next scan reports it again.
    detailed = result["diff"]
    has_previous = result["previous_snapshot_id"] is not None
    violations = evaluate_diff_alerts(detailed, rules) if has_previous else []
    report_paths = [write_report(detailed, path, violations) for path in args.report or []]
    save_scan(result, cfg)

    for warning in result["warnings"]:
        print(f"warning: {warning}", file=sys.stderr)
    if has_previous:
        summary = {k: detailed[k] for k in ("added", "changed", "removed")}
        summary["counts"] = {k: detailed["counts"][k] for k in ("added", "changed", "removed")}
        print("Change report:", json.dumps(summary))
        print(export_diff_text(detailed, cfg.extraction.price_fields), end="")
    else:
        print("No previous snapshot found - this is the first snapshot.")
    if result["unchanged"]:
        print(f"No changes since snapshot {result['snapshot_id']}; nothing new saved.")
    else:
        print(f"Saved new snapshot with ID {result['snapshot_id']}")
    for path in report_paths:
        print(f"Wrote report to {path}")
    _print_alerts(violations)
    return 1 if (violations and args.fail_on_alert) else 0


def _cmd_diff(args) -> int:
    """Compare two catalogue pages directly, without reading or writing snapshot history."""
    cfg = _config_from_args(args)
    warnings: list = []
    try:
        old_records = extract_for_snapshot(read_source(args.old, cfg, refresh=True, warnings=warnings)[0], cfg)
        new_records = extract_for_snapshot(read_source(args.new, cfg, refresh=True, warnings=warnings)[0], cfg)
    except RetrievalError as e:
        return _fail(_fetch_failure(e), exit_code_for(e))
    except FileNotFoundError as e:
        return _fail(str(e))
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    detailed = compute_detailed_diff(new_records, old_records, price_fields=cfg.extraction.price_fields)
    violations = evaluate_diff_alerts(detailed, _alert_rules_from_args(args))
    report_paths = [write_report(detailed, path, violations) for path in args.report or []]
    print(export_diff_text(detailed, cfg.extraction.price_fields), end="")
    for path in report_paths:
        print(f"Wrote report to {path}")
    _print_alerts(violations)
    return 1 if (violations and args.fail_on_alert) else 0


def _cmd_demo(args) -> int:
    """Run the offline end-to-end demo on the bundled sample supplier catalogues."""
    from .demo import run_demo

    return run_demo(args.out)


def _alert_rules_from_args(args) -> AlertRules:
    """Build AlertRules from the config's optional "alerts" block plus CLI overrides."""
    data = {}
    config_path = getattr(args, "config", None)
    if config_path:
        alerts = load_config(config_path).extras.get("alerts")
        if alerts is not None:
            if not isinstance(alerts, dict):
                raise ConfigValidationError(f"{config_path}: alerts must be an object")
            data = dict(alerts)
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
        return _fail(str(e))
    if args.max_runs is not None and args.max_runs < 1:
        return _fail("--max-runs must be >= 1")

    cfg = _config_from_args(args, scanning=True)
    rules = _alert_rules_from_args(args)
    total_alerts = 0
    last_failure = None  # exception of the latest run, None when it worked

    def _on_run(run) -> None:
        nonlocal total_alerts, last_failure
        last_failure = None if run.ok else (run.exception or RuntimeError(run.error))
        if not run.ok:
            print(f"[{run.started_at}] run {run.run}: scan failed: {run.error}"
                  + (" (webhook notified)" if run.notified else ""), file=sys.stderr, flush=True)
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

    runs_label = f"{args.max_runs} run(s)" if args.max_runs else "until Ctrl-C"
    print(f"Watching {redact_url(args.source)} every {args.every} ({runs_label}).", flush=True)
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
            refresh=not args.offline,  # a watch that re-read the disk cache would never see a change
            allow_mass_removal=args.allow_mass_removal,
            report_path=args.report,
            webhook_url=webhook,
            notify_on=args.notify_on,
        )
    except KeyboardInterrupt:
        print("Stopped.", flush=True)
        return EXIT_INTERRUPTED
    if args.fail_on_alert and total_alerts:
        return EXIT_ALERT
    # A bounded watch (cron, CI) whose last scan failed must not report success.
    if args.max_runs and last_failure is not None:
        return exit_code_for(last_failure)
    return EXIT_OK


def template_config(template_id: str):
    """A built-in template as a ready-to-use flat config, or None for an unknown id."""
    from .templates import get_template

    tmpl = get_template(template_id)
    if tmpl is None:
        return None
    flat = _default_config()
    flat.update({
        "schema": dict(tmpl.schema),
        "required_fields": sorted(tmpl.required_fields),
        "price_fields": sorted(tmpl.price_fields),
        "unique_key_fields": sorted(tmpl.unique_key_fields),
        "column_indexes": dict(tmpl.column_indexes),
    })
    return flat


def _cmd_templates(args) -> int:
    """List built-in catalogue templates or print one as a ready-to-use config."""
    from .templates import list_templates

    if args.template_id:
        flat = template_config(args.template_id)
        if flat is None:
            return _fail(f"Unknown template: {args.template_id}")
        print(json.dumps(flat, indent=2))
        return 0
    for tmpl in list_templates():
        print(f"{tmpl.id:<18} {tmpl.category:<14} {tmpl.name} - {tmpl.description}")
    return 0


def _cmd_guide(args) -> int:
    """Print the step-by-step guide (the same tours as ? in the desktop app)."""
    from .guide import TOURS, get_tour, render_text

    if args.list:
        for tour in TOURS:
            print(f"{tour.id:<10} {tour.title}")
        return 0
    tour = get_tour(args.tour) if args.tour else None
    if args.tour and tour is None:
        return _fail(f"Unknown tour: {args.tour} (choose from {', '.join(t.id for t in TOURS)})")
    print(render_text(tour), end="")
    return 0


def _cmd_check_update(args) -> int:
    """Ask GitHub Releases whether a newer PlumbScout is out; exit 3 when it cannot be reached."""
    from . import updater

    if updater.disabled_by_env():
        print(f"Update checks are turned off ({updater.ENV_DISABLE} is set).")
        return EXIT_OK
    try:
        print(updater.check().message())
    except updater.UpdaterError as exc:
        return _fail(f"could not check for updates: {exc}", EXIT_RUNTIME)
    return EXIT_OK


def _cmd_gui(args) -> int:
    """Launch the native PySide6 Qt 6 desktop application."""
    from .gui import main as gui_main
    return gui_main()


def _add_alert_args(parser, stop_text: str = "Exit with status 1 when an alert rule fires") -> None:
    parser.add_argument("--report", type=Path, action="append",
                        help="Write the diff report; the extension picks the format: .html, .json, .md, "
                             ".csv, .txt or .xml (JUnit). Repeat for several formats")
    parser.add_argument("--max-rise", type=float, help="Alert when a price rises by >= this %% (0 disables)")
    parser.add_argument("--max-drop", type=float, help="Alert when a price drops by >= this %% (0 disables)")
    parser.add_argument("--max-removed", type=int, help="Alert when >= N rows disappear (0 disables)")
    parser.add_argument("--max-added", type=int, help="Alert when >= N rows appear (0 disables)")
    parser.add_argument("--fail-on-alert", action="store_true", help=stop_text)


def _config_from_args(args, scanning: bool = False) -> PlumbScoutConfig:
    if getattr(args, "config", None):
        cfg = load_config(args.config)
        if scanning:  # only a scan or watch starts a new baseline
            _warn_legacy_history(cfg, args.config)
    else:
        cfg = PlumbScoutConfig.from_dict(dict(DEFAULT_CONFIG))
    keep = getattr(args, "keep", None)
    if keep is not None:
        if keep < 0:
            raise ValueError("--keep must be >= 0 (0 keeps every snapshot)")
        cfg.snapshot.keep_snapshots = keep
    return cfg


def _warn_legacy_history(cfg: PlumbScoutConfig, config_path: Path) -> None:
    """Before 1.2.0 a relative history_dir followed the working directory; say where the old history is."""
    legacy = find_legacy_history(cfg.snapshot.history_dir, legacy_history_candidates(config_path))
    if legacy is not None:
        print(f"warning: no snapshots in {cfg.snapshot.history_dir}, but {legacy.resolve()} has snapshots, "
              "possibly from an older version, so this scan starts a new baseline. If they belong to this "
              f"config, first run: plumbscout import-history --config {config_path}", file=sys.stderr)


def _cmd_import_history(args) -> int:
    """Copy (never move) an older history folder into the config's history folder."""
    cfg = load_config(args.config)
    destination = cfg.snapshot.history_dir
    source = args.source or find_legacy_history(destination, legacy_history_candidates(args.config))
    if source is None:
        if has_snapshots(destination):
            return _fail(f"{destination} already has snapshots; nothing to import.")
        return _fail(f"no older history found for {args.config}. "
                     "Pass the old folder with --from PATH.")
    try:
        copied = copy_history(source, destination)
    except FileExistsError as exc:
        return _fail(f"{exc}. Import into an empty history folder, or keep the current one.")
    print(f"Copied {copied} snapshot(s) from {Path(source).resolve()} to {destination}. "
          "The old folder was not changed; delete it yourself once scans look right.")
    return EXIT_OK


def _add_keep_arg(parser) -> None:
    parser.add_argument("--keep", type=int, metavar="N", default=None,
                        help="Keep only the newest N snapshots and delete older ones "
                             "(default: keep_snapshots from the config, which is 0 = keep all)")


def _add_mass_removal_arg(parser) -> None:
    parser.add_argument(
        "--allow-mass-removal", action="store_true",
        help="Accept a scan in which more than half of the known products disappeared "
             "(by default it is rejected as a broken extraction and nothing is saved)",
    )


_EXAMPLES = """examples:
  plumbscout demo                                  offline walkthrough, no setup needed
  plumbscout templates named_catalogue > scout.json
  plumbscout scan catalogue.html --config scout.json
  plumbscout scan https://supplier.example/prices --config scout.json --max-rise 5 --fail-on-alert
  plumbscout diff old.html new.html --config scout.json --report changes.md
  plumbscout watch https://supplier.example/prices --config scout.json --every 6h
  plumbscout mcp setup --client claude-desktop     use it from Claude, Cursor, VS Code, Codex...
  plumbscout guide                                 step-by-step guide to the screens and commands

Run "plumbscout <command> --help" for a command's options. Exit codes: 0 ok, 1 alert
(with --fail-on-alert), 2 usage/config/input error, 3 network or runtime error, 130 interrupted.
"""


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="plumbscout",
        description="Extract supplier catalogue tables, snapshot them, and catch price changes.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=_EXAMPLES,
    )
    parser.add_argument("--version", action="version", version=f"plumbscout {__version__}")
    parser.add_argument("--debug", action="store_true",
                        help="Show the full traceback on errors (also PLUMB_DEBUG=1)")
    subparsers = parser.add_subparsers(dest="command", title="commands", metavar="<command>")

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

    import_parser = subparsers.add_parser(
        "import-history",
        help="Copy snapshots from an older history folder into the config's history folder",
        description="Versions before 1.2.0 kept a relative history_dir under the working directory. "
                    "This copies those snapshots next to the config so scans keep comparing. "
                    "Nothing is moved or deleted, and it refuses if the destination already has snapshots.",
    )
    import_parser.add_argument("--config", type=Path, required=True, help="Configuration JSON to import into")
    import_parser.add_argument("--from", dest="source", type=Path, default=None,
                               help="Old history folder (default: found automatically)")
    import_parser.set_defaults(func=_cmd_import_history)

    cache_parser = subparsers.add_parser("cache", help="Manage disk cache for retrievals")
    cache_parser.add_argument("--clear", action="store_true", help="Clear all cached content")
    cache_parser.add_argument("--config", type=Path, help="Configuration JSON whose cache_dir to clear")
    cache_parser.set_defaults(func=_cmd_cache)

    scan_parser = subparsers.add_parser("scan", help="Scan local HTML or URL and update snapshot history")
    scan_parser.add_argument("source", help="HTML or .csv file, or allowlisted URL")
    scan_parser.add_argument("--config", type=Path, help="Path to configuration JSON file")
    scan_parser.add_argument("--offline", action="store_true", help="Use only cached content")
    scan_parser.add_argument("--refresh", action="store_true",
                             help="Accepted for compatibility: scan always fetches the live page unless --offline")
    _add_alert_args(scan_parser)
    _add_mass_removal_arg(scan_parser)
    _add_keep_arg(scan_parser)
    scan_parser.set_defaults(func=_cmd_scan)

    diff_parser = subparsers.add_parser(
        "diff", help="Compare two catalogue pages (old, new) without touching snapshot history"
    )
    diff_parser.add_argument("old", help="Older catalogue: HTML or .csv file, or allowlisted URL")
    diff_parser.add_argument("new", help="Newer catalogue: HTML or .csv file, or allowlisted URL")
    diff_parser.add_argument("--config", type=Path, help="Path to configuration JSON file")
    _add_alert_args(diff_parser)
    diff_parser.set_defaults(func=_cmd_diff)

    demo_parser = subparsers.add_parser(
        "demo", help="Offline demo: compare two bundled supplier catalogues and raise price alerts"
    )
    demo_parser.add_argument("--out", type=Path, default=Path("plumbscout-demo"),
                             help="Folder for the sample catalogues and reports (default: ./plumbscout-demo)")
    demo_parser.set_defaults(func=_cmd_demo)

    watch_parser = subparsers.add_parser(
        "watch", help="Re-scan a source on a schedule and alert/notify on price changes"
    )
    watch_parser.add_argument("source", help="HTML or .csv file, or allowlisted URL")
    watch_parser.add_argument("--config", type=Path, help="Path to configuration JSON file")
    watch_parser.add_argument("--every", default="1h", help="Interval: 30s, 15m, 6h, 1d (default: 1h)")
    watch_parser.add_argument("--max-runs", type=int, default=None, help="Stop after N scans (default: run forever)")
    watch_parser.add_argument("--offline", action="store_true", help="Use only cached content")
    watch_parser.add_argument("--refresh", action="store_true",
                              help="Accepted for compatibility: watch always fetches the live page unless --offline")
    _add_mass_removal_arg(watch_parser)
    _add_keep_arg(watch_parser)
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

    guide_parser = subparsers.add_parser(
        "guide", help="Step-by-step guide to PlumbScout's screens and commands (the app's ? guide)")
    guide_parser.add_argument("tour", nargs="?", help="Show one tour (see --list); default: all of them")
    guide_parser.add_argument("--list", action="store_true", help="List the tours")
    guide_parser.set_defaults(func=_cmd_guide)

    update_parser = subparsers.add_parser(
        "check-update", help="Check GitHub Releases for a newer PlumbScout (off with PLUMBSCOUT_NO_UPDATE_CHECK=1)")
    update_parser.set_defaults(func=_cmd_check_update)

    gui_parser = subparsers.add_parser("gui", help="Launch the PlumbScout native Qt 6 desktop app")
    gui_parser.set_defaults(func=_cmd_gui)

    mcp_parser = subparsers.add_parser(
        "mcp", help="Run the local MCP server for AI apps (stdio), or 'mcp setup' to connect one",
        description="With no subcommand: serve PlumbScout's tools over stdio to Claude, Cursor, VS Code or a "
                    "terminal agent. The tools only read local files; none fetches a URL or sends a webhook.",
    )
    mcp_parser.set_defaults(func=lambda a: mcp.cmd_mcp_serve())
    setup_parser = mcp_parser.add_subparsers(dest="mcp_command", metavar="setup").add_parser(
        "setup", help="Connect PlumbScout to an AI app (no --client: list what each client needs)")
    setup_parser.add_argument("--client", choices=mcp.CLIENTS, help="The app to connect")
    setup_parser.add_argument("--print", dest="print_only", action="store_true",
                              help="Print the entry or command and change no file")
    setup_parser.set_defaults(func=lambda a: mcp.cmd_mcp_setup(a.client, a.print_only))

    skill_parser = subparsers.add_parser("skill", help="Install the PlumbScout Claude skill, or print where it is")
    skill_parser.add_argument("action", choices=["install", "path"],
                              help="install: copy to ~/.claude/skills/plumbscout/; path: print the packaged file")
    skill_parser.set_defaults(func=lambda a: mcp.cmd_skill(a.action))

    # Windows consoles redirected to a file or pipe use cp1252; a scraped "→" must not crash a scan.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2

    debug = args.debug or os.environ.get("PLUMB_DEBUG", "") not in ("", "0")
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return EXIT_INTERRUPTED
    except Exception as e:  # noqa: BLE001 - every error becomes one line and a documented exit code
        if debug:
            traceback.print_exc()
        code = exit_code_for(e)
        known = isinstance(e, (RetrievalError, OSError)) or code == EXIT_USAGE
        detail = str(e) if known else f"unexpected {type(e).__name__}: {e} (run with --debug for details)"
        return _fail(detail, code)



if __name__ == "__main__":
    raise SystemExit(main())
