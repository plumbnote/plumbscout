"""Scheduled ("watch") scans, report writing, and webhook notifications.

This module is Qt-free so the same scheduling logic powers the CLI ``watch``
command, cron/CI jobs, and the desktop app's auto-scan timer.
"""

from __future__ import annotations

import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .alerts import AlertRules, AlertViolation, evaluate_diff_alerts
from .config import PlumbScoutConfig
from .retrieval import RetrievalError, assert_public_host, redact_url
from .diff_service import (
    export_diff_csv,
    export_diff_html,
    export_diff_json,
    export_diff_junit,
    export_diff_markdown,
    export_diff_text,
    is_unchanged,
    run_scan_workflow,
    save_scan,
)

_INTERVAL_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([smhd]?)\s*$", re.IGNORECASE)
_UNIT_SECONDS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}

#: Shortest interval allowed between scans; protects supplier sites from hammering.
MIN_INTERVAL_SECONDS = 10.0


def parse_interval(text: str) -> float:
    """Parse ``"90"``, ``"30s"``, ``"15m"``, ``"6h"`` or ``"1d"`` into seconds.

    Raises ValueError for malformed input or intervals shorter than
    :data:`MIN_INTERVAL_SECONDS`.
    """
    match = _INTERVAL_RE.match(str(text or ""))
    if not match:
        raise ValueError(f"Invalid interval {text!r} (use e.g. 30s, 15m, 6h, 1d)")
    seconds = float(match.group(1)) * _UNIT_SECONDS[match.group(2).lower()]
    if seconds < MIN_INTERVAL_SECONDS:
        raise ValueError(f"Interval must be at least {MIN_INTERVAL_SECONDS:g} seconds")
    return seconds


def render_report(diff_result: Dict[str, Any], fmt: str, alerts: Optional[List[AlertViolation]] = None) -> str:
    """Render a detailed diff as json, csv, md, html, txt or JUnit xml (which also lists the alerts)."""
    fmt = fmt.lower().lstrip(".")
    if fmt in ("xml", "junit"):
        return export_diff_junit(diff_result, alerts or [])
    if fmt == "json":
        return export_diff_json(diff_result)
    if fmt == "csv":
        return export_diff_csv(diff_result)
    if fmt in ("md", "markdown"):
        return export_diff_markdown(diff_result)
    if fmt in ("html", "htm"):
        return export_diff_html(diff_result)
    if fmt in ("txt", "text"):
        return export_diff_text(diff_result)
    raise ValueError(f"Unsupported report format: {fmt!r} (use json, csv, md, html, txt or xml for JUnit)")


def write_report(diff_result: Dict[str, Any], path: Path, alerts: Optional[List[AlertViolation]] = None) -> Path:
    """Write a diff report, picking the format from the file extension (.xml is JUnit)."""
    path = Path(path)
    content = render_report(diff_result, path.suffix or "json", alerts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="")
    return path


def validate_webhook_url(url: str) -> str:
    """Accept only https:// webhook URLs (http://localhost is allowed for testing)."""
    url = (url or "").strip()
    if re.match(r"^https://[^/@\s]+(/|$)", url):  # no user:pass@ tricks in the authority
        return url
    if re.match(r"^http://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(/|$)", url):
        return url
    raise ValueError("Webhook URL must use https:// (http:// is only allowed for localhost)")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A webhook that redirects is refused: the payload must only go where the user pointed it."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "webhook redirects are not followed", headers, fp)


_webhook_opener = urllib.request.build_opener(_NoRedirect)


def _chat_fields(summary: str) -> Dict[str, Any]:
    """The human summary for Slack (``text``) and Discord (``content``), safe to post.

    ``&``, ``<`` and ``>`` are Slack's control characters (``<!channel>``, ``<@U123>``); Discord
    shows entities literally, so only ``text`` is escaped. An ``@`` followed by a word pings
    people on Discord, so a product called ``@everyone`` gets a zero-width space after the ``@``
    and Discord is told never to resolve mentions.
    """
    summary = summary.replace("@", "@​")
    slack = summary.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return {"text": slack, "content": summary[:2000], "allowed_mentions": {"parse": []}}


def build_webhook_payload(
    source: str,
    diff_result: Dict[str, Any],
    alerts: List[AlertViolation],
    snapshot_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a JSON payload that Slack, Discord and generic receivers all accept.

    ``text`` (Slack) and ``content`` (Discord) carry a human summary; the
    structured fields carry the machine-readable detail.
    """
    counts = diff_result.get("counts") or {}
    source = redact_url(source)  # a catalogue URL may carry a token; the webhook is a third party
    summary = (
        f"PlumbScout: {source} — added {counts.get('added', 0)}, "
        f"changed {counts.get('changed', 0)}, removed {counts.get('removed', 0)}"
    )
    if alerts:
        summary += f" · {len(alerts)} alert(s): " + "; ".join(a.message for a in alerts[:3])
        if len(alerts) > 3:
            summary += f" (+{len(alerts) - 3} more)"
    return {
        **_chat_fields(summary),
        "source": source,
        "snapshot_id": snapshot_id,
        "counts": counts,
        "alerts": [
            {"severity": a.severity, "rule": a.rule, "message": a.message, "unique_key": a.unique_key}
            for a in alerts
        ],
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def post_webhook(url: str, payload: Dict[str, Any], timeout: float = 10.0) -> int:
    """POST a JSON payload to a webhook; returns the HTTP status code."""
    url = validate_webhook_url(url)
    if url.startswith("https://"):  # the explicit http://localhost test target is the only local one
        parts = urllib.parse.urlsplit(url)
        try:
            assert_public_host(parts.hostname or "", parts.port or 443)
        except RetrievalError as exc:
            raise ValueError(f"Webhook refused: {exc}") from exc
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "PlumbScout"},
        method="POST",
    )
    with _webhook_opener.open(request, timeout=timeout) as response:  # scheme and host validated above
        return int(response.status)


def has_changes(diff_result: Dict[str, Any]) -> bool:
    counts = diff_result.get("counts") or {}
    return any(int(counts.get(k, 0) or 0) > 0 for k in ("added", "changed", "removed"))


@dataclass
class WatchRun:
    """Outcome of one scheduled scan."""

    run: int
    started_at: str
    ok: bool
    diff: Dict[str, Any] = field(default_factory=dict)
    alerts: List[AlertViolation] = field(default_factory=list)
    snapshot_id: Optional[str] = None
    error: Optional[str] = None
    notified: bool = False
    exception: Optional[BaseException] = field(default=None, repr=False, compare=False)  # why the scan failed


def scan_once(
    source: str,
    config: PlumbScoutConfig,
    rules: AlertRules,
    *,
    run: int = 1,
    offline: bool = False,
    refresh: bool = False,
    save: bool = True,
    allow_mass_removal: bool = False,
    report_path: "Optional[Path | List[Path]]" = None,
    webhook_url: Optional[str] = None,
    notify_on: str = "alerts",
) -> WatchRun:
    """Run one scan, evaluate alerts, write the report, and notify the webhook.

    ``notify_on`` is ``"alerts"`` (only when a rule fires), ``"changes"`` (any
    added/changed/removed row) or ``"always"``.
    """
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        # Saved only after the report and the webhook: a change that was never delivered
        # must still be a change on the next run.
        result = run_scan_workflow(
            source, config, offline=offline, refresh=refresh, save=False, allow_mass_removal=allow_mass_removal
        )
    except Exception as exc:  # noqa: BLE001 — a failed run must not kill the watch loop
        return WatchRun(run=run, started_at=started, ok=False, error=str(exc), exception=exc)
    if save:  # the id the snapshot will get, so the webhook can name it
        result["snapshot_id"] = result["previous_snapshot_id"] if is_unchanged(result) else str(uuid.uuid4())

    diff = result.get("diff") or {}
    # The first scan has nothing to compare against: every row is "added" and no rule should fire.
    alerts = evaluate_diff_alerts(diff, rules) if result.get("previous_snapshot_id") else []
    outcome = WatchRun(
        run=run,
        started_at=started,
        ok=True,
        diff=diff,
        alerts=alerts,
        snapshot_id=result.get("snapshot_id"),
    )
    problems: List[str] = []
    for path in [report_path] if isinstance(report_path, (str, Path)) else report_path or []:
        try:
            write_report(diff, path, alerts)
        except (OSError, ValueError) as exc:  # a full disk or locked file must not stop the watch
            problems.append(f"report not written: {exc}")

    should_notify = (
        notify_on == "always"
        or (notify_on == "changes" and has_changes(diff))
        or (notify_on == "alerts" and bool(alerts))
    )
    if webhook_url and should_notify:
        failure = _notify(webhook_url, build_webhook_payload(source, diff, alerts, outcome.snapshot_id))
        outcome.notified = failure is None
        if failure:
            problems.append(failure + "; the change is not saved and is reported again next run")
            save = False
    outcome.error = "; ".join(problems) or None
    if not save:
        outcome.snapshot_id = None
        return outcome
    try:
        save_scan(result, config)
    except Exception as exc:  # noqa: BLE001 — a failed save must not kill the watch loop
        return WatchRun(run=run, started_at=started, ok=False, error=f"snapshot not saved: {exc}", exception=exc)
    return outcome


def _notify(webhook_url: str, payload: Dict[str, Any]) -> Optional[str]:
    """POST to the webhook; return an error text instead of raising, whatever the receiver does."""
    try:
        post_webhook(webhook_url, payload)
    except (OSError, ValueError, http.client.HTTPException) as exc:  # URLError is an OSError
        return f"webhook failed: {str(exc) or type(exc).__name__}"
    return None


def build_status_payload(source: str, status: str, error: Optional[str] = None) -> Dict[str, Any]:
    """Webhook payload for a watch that started failing (``"failed"``) or works again (``"recovered"``)."""
    source = redact_url(source)
    if status == "failed":
        summary = (
            f"PlumbScout: scan of {source} FAILED: {error}. Nothing was saved and no changes "
            f"will be reported until it works again."
        )
    else:
        summary = f"PlumbScout: scan of {source} is working again."
    return {
        **_chat_fields(summary),
        "source": source,
        "status": status,
        "error": error,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def run_watch(
    source: str,
    config: PlumbScoutConfig,
    rules: AlertRules,
    *,
    interval: float,
    max_runs: Optional[int] = None,
    on_run: Optional[Callable[[WatchRun], None]] = None,
    stop_on_alert: bool = False,
    sleep: Callable[[float], None] = time.sleep,
    **scan_kwargs: Any,
) -> List[WatchRun]:
    """Scan ``source`` every ``interval`` seconds until ``max_runs`` is reached.

    ``max_runs=None`` runs until interrupted (Ctrl+C) and returns only the last
    run, so a long watch does not keep every diff in memory. ``sleep`` is
    injectable for tests.
    """
    if max_runs is not None and max_runs < 1:
        raise ValueError("max_runs must be >= 1")
    runs: List[WatchRun] = []
    run = 0
    webhook_url = scan_kwargs.get("webhook_url")
    was_ok: Optional[bool] = None
    while max_runs is None or run < max_runs:
        run += 1
        outcome = scan_once(source, config, rules, run=run, **scan_kwargs)
        # A watch that keeps failing would otherwise go quiet for ever. Tell the webhook once
        # when it breaks and once when it recovers, not on every interval.
        if webhook_url and outcome.ok is not was_ok and (not outcome.ok or was_ok is False):
            status = "recovered" if outcome.ok else "failed"
            failure = _notify(webhook_url, build_status_payload(source, status, outcome.error))
            if failure:
                outcome.error = "; ".join(filter(None, [outcome.error, failure]))
            elif not outcome.ok:
                outcome.notified = True
        was_ok = outcome.ok
        if max_runs is None:
            runs[:] = [outcome]
        else:
            runs.append(outcome)
        if on_run is not None:
            on_run(outcome)
        if stop_on_alert and outcome.alerts:
            break
        if max_runs is not None and run >= max_runs:
            break
        sleep(interval)
    return runs
