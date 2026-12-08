"""Regression tests for the failure modes a price monitor must never get wrong.

The central rule: a scan that fails (empty page, timeout, changed layout) is an
error. It is never recorded, and never reported as "every product removed".
"""

import csv
import io
import json
import threading
import time
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from plumbscout.alerts import AlertRules, evaluate_diff_alerts
from plumbscout.cli import main
from plumbscout.config import ConfigValidationError, PlumbScoutConfig, RetrievalConfig
from plumbscout.diff_service import (
    SuspectExtractionError,
    compute_detailed_diff,
    export_diff_csv,
    export_diff_html,
    export_diff_text,
    extract_for_snapshot,
    run_scan_workflow,
)
from plumbscout.extraction import Extractor, ValidationError, parse_price
from plumbscout.retrieval import RetrievalError, Retriever, redact_url
from plumbscout.scheduler import build_webhook_payload, post_webhook, scan_once, validate_webhook_url
from plumbscout.snapshot import SnapshotHistory, _canonical

GOOD = (
    "<table><tr><th>SKU</th><th>Price</th></tr>"
    "<tr><td>A1</td><td>10.00</td></tr><tr><td>A2</td><td>20.00</td></tr>"
    "<tr><td>A3</td><td>5.00</td></tr><tr><td>A4</td><td>7.50</td></tr></table>"
)


def _cfg(tmp_path, **extra):
    return PlumbScoutConfig.from_dict({"history_dir": str(tmp_path / "history"), **extra})


def _page(tmp_path, name, html):
    path = tmp_path / name
    path.write_text(html, encoding="utf-8")
    return str(path)


def _records(rows):
    return [{"unique_key": key, "data": data} for key, data in rows]


class _Server:
    """Local HTTP server whose behaviour is one handler function."""

    def __init__(self, respond):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                # Drain the request body first: closing a socket with unread data makes Windows
                # reset the connection, and the client then sees a reset instead of our response.
                self.body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                respond(self)

            do_POST = do_GET

            def log_message(self, *args):
                pass

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/catalogue"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


def _send(handler, body: bytes, status=200, content_type="text/html; charset=utf-8", headers=()):
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(body)))
    for name, value in headers:
        handler.send_header(name, value)
    handler.end_headers()
    handler.wfile.write(body)


def _local_cfg(tmp_path, **extra):
    return _cfg(tmp_path, allowlist=["127.0.0.1"], allow_private_hosts=True, pacing_delay=0, **extra)


# ---------------------------------------------------------------------------
# A failed extraction is never "every product removed"
# ---------------------------------------------------------------------------

BROKEN_PAGES = {
    "empty page": "",
    "maintenance page without a table": "<html><body><h1>Back soon</h1></body></html>",
    "table with only a header row": "<table><tr><th>SKU</th><th>Price</th></tr></table>",
    "columns swapped by a redesign": "<table><tr><td>10.00</td><td>A1</td></tr><tr><td>20.00</td><td>A2</td></tr></table>",
    "extra leading column": "<table><tr><td>1</td><td>A1</td><td>10.00</td></tr><tr><td>2</td><td>A2</td><td>20.00</td></tr></table>",
    "names where SKUs used to be": (
        "<table><tr><td>Widget</td><td>10.00</td></tr><tr><td>Gadget</td><td>20.00</td></tr>"
        "<tr><td>Gizmo</td><td>5.00</td></tr><tr><td>Doohickey</td><td>7.50</td></tr></table>"
    ),
    "page cut off after the first row": "<table><tr><td>A1</td><td>10.00</td></tr>",
}


@pytest.mark.parametrize("label", sorted(BROKEN_PAGES))
def test_broken_page_is_an_error_not_a_mass_removal(tmp_path, label):
    cfg = _cfg(tmp_path)
    history = SnapshotHistory(cfg.snapshot)
    run_scan_workflow(_page(tmp_path, "good.html", GOOD), cfg)
    before = history.list_snapshots()

    with pytest.raises(ValidationError):
        run_scan_workflow(_page(tmp_path, "broken.html", BROKEN_PAGES[label]), cfg)

    assert history.list_snapshots() == before, "a failed scan must not write to history"
    assert len(history.latest_snapshot()["records"]) == 4


def test_cli_scan_of_broken_page_exits_non_zero_and_reports_no_removals(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["scan", _page(tmp_path, "good.html", GOOD)]) == 0
    capsys.readouterr()

    code = main(["scan", _page(tmp_path, "broken.html", BROKEN_PAGES["names where SKUs used to be"]), "--fail-on-alert"])

    out = capsys.readouterr()
    assert code == 2
    assert "Nothing was saved" in out.err
    assert "removed" not in out.out and "ALERT" not in out.err
    assert len(SnapshotHistory(PlumbScoutConfig.from_dict({}).snapshot).list_snapshots()) == 1


def test_watch_run_on_broken_page_fails_without_alerts_or_webhook(tmp_path):
    cfg = _cfg(tmp_path)
    run_scan_workflow(_page(tmp_path, "good.html", GOOD), cfg)
    run = scan_once(
        _page(tmp_path, "broken.html", ""), cfg, AlertRules(),
        webhook_url="http://127.0.0.1:9/never-called", notify_on="always",
    )
    assert run.ok is False and run.alerts == [] and run.notified is False
    assert "No table rows" in run.error


def test_timeout_and_server_errors_leave_history_untouched(tmp_path):
    def slow(handler):
        time.sleep(1.5)
        _send(handler, GOOD.encode())

    cfg = _local_cfg(tmp_path, timeout=0.3)
    history = SnapshotHistory(cfg.snapshot)
    with _Server(lambda h: _send(h, GOOD.encode())) as ok:
        run_scan_workflow(ok.url, cfg, refresh=True)
    for respond in (slow, lambda h: _send(h, b"oops", status=500), lambda h: _send(h, b"")):
        with _Server(respond) as server:
            with pytest.raises(RetrievalError):
                run_scan_workflow(server.url, cfg, refresh=True)
    assert len(history.list_snapshots()) == 1


def test_real_mass_removal_needs_an_explicit_override(tmp_path):
    cfg = _cfg(tmp_path)
    run_scan_workflow(_page(tmp_path, "good.html", GOOD), cfg)
    shrunk = _page(tmp_path, "shrunk.html", "<table><tr><td>A1</td><td>10.00</td></tr></table>")

    with pytest.raises(SuspectExtractionError, match="3 of 4 known products"):
        run_scan_workflow(shrunk, cfg)
    result = run_scan_workflow(shrunk, cfg, allow_mass_removal=True)
    assert result["diff"]["removed"] == ["A2", "A3", "A4"]


def test_ordinary_removals_still_pass(tmp_path):
    cfg = _cfg(tmp_path)
    run_scan_workflow(_page(tmp_path, "good.html", GOOD), cfg)
    half = "<table><tr><td>A1</td><td>10.00</td></tr><tr><td>A2</td><td>20.00</td></tr></table>"
    result = run_scan_workflow(_page(tmp_path, "half.html", half), cfg)
    assert result["diff"]["counts"]["removed"] == 2


# ---------------------------------------------------------------------------
# Duplicate SKUs, missing prices, currencies, changing structure
# ---------------------------------------------------------------------------

def _extractor(**overrides):
    data = {"schema": {"sku": "str", "price": "decimal"}, **overrides}
    return Extractor(PlumbScoutConfig.from_dict(data).extraction)


def test_exact_duplicate_rows_collapse_with_a_warning():
    extractor = _extractor()
    records = extractor.extract_table(
        "<table><tr><td>A1</td><td>10.00</td></tr><tr><td>A1</td><td>10.00</td></tr><tr><td>A2</td><td>3</td></tr></table>"
    )
    assert [r["sku"] for r in records] == ["A1", "A2"]
    assert extractor.warnings == ["Row 2 skipped: exact duplicate of 'A1'"]


def test_conflicting_duplicate_sku_is_rejected_with_a_fix():
    with pytest.raises(ValidationError, match="Row 2: duplicate unique key 'A1'.*unique_key_fields"):
        _extractor().extract_table("<table><tr><td>A1</td><td>10.00</td></tr><tr><td>A1</td><td>11.00</td></tr></table>")


def test_missing_required_price_names_the_row():
    with pytest.raises(ValidationError, match="Row 2: required field 'price' is missing"):
        _extractor().extract_table("<table><tr><td>A1</td><td>10.00</td></tr><tr><td>A2</td><td> </td></tr></table>")


def test_missing_optional_price_is_kept_and_alerted(tmp_path):
    cfg = _cfg(tmp_path, required_fields=["sku"])
    run_scan_workflow(_page(tmp_path, "good.html", GOOD), cfg)
    result = run_scan_workflow(_page(tmp_path, "new.html", GOOD.replace("<td>20.00</td>", "<td></td>")), cfg)

    row = result["diff"]["rows"][0]
    assert (row["unique_key"], row["current_data"]["price"], row["price_missing"]) == ("A2", None, ["price"])
    assert row["price_deltas"] == {}
    alerts = evaluate_diff_alerts(result["diff"], AlertRules())
    assert [(a.rule, a.unique_key) for a in alerts] == [("price_missing", "A2")]
    assert "price 20.00 -> (missing)" in export_diff_text(result["diff"], ["price"])


@pytest.mark.parametrize("text, amount, currency", [
    ("24.00", "24.00", None),
    ("€24.00", "24.00", "EUR"),
    ("24,00 EUR", "24.00", "EUR"),
    ("USD 1,299.50", "1299.50", "USD"),
    ("1.299,50 €", "1299.50", "EUR"),
    ("£ 1 299,00", "1299.00", "GBP"),
    ("1,299", "1299", None),
    ("12,5", "12.5", None),
    ("1.299.000", "1299000", None),
    ("$0", "0", "USD"),
])
def test_parse_price(text, amount, currency):
    assert parse_price(text) == (Decimal(amount), currency)


@pytest.mark.parametrize("text", ["", "POA", "call us", "12 per 100", "1-2", "from 9.99 each"])
def test_parse_price_refuses_to_guess(text):
    with pytest.raises(ValueError):
        parse_price(text)


def test_currency_change_is_flagged_and_never_compared_as_a_number(tmp_path):
    cfg = _cfg(tmp_path)
    euro = GOOD.replace("<td>10.00</td>", "<td>€10.00</td>")
    run_scan_workflow(_page(tmp_path, "eur.html", euro), cfg)
    result = run_scan_workflow(_page(tmp_path, "usd.html", euro.replace("€10.00", "$12.00")), cfg)

    row = result["diff"]["rows"][0]
    assert row["changed_fields"] == ["price", "price_currency"]
    assert row["currency_changed"] is True and row["price_deltas"] == {}
    alerts = evaluate_diff_alerts(result["diff"], AlertRules())
    assert [a.rule for a in alerts] == ["currency_changed"]
    assert "EUR to USD" in alerts[0].message


def test_explicit_currency_column_change_is_flagged():
    old = _records([("A1", {"sku": "A1", "currency": "EUR", "price": "10"})])
    new = _records([("A1", {"sku": "A1", "currency": "USD", "price": "10"})])
    diff = compute_detailed_diff(new, old, price_fields=["price"])
    assert [a.rule for a in evaluate_diff_alerts(diff, AlertRules())] == ["currency_changed"]


def test_section_heading_rows_are_skipped_not_fatal():
    extractor = _extractor(schema={"sku": "str", "name": "str", "price": "decimal"})
    records = extractor.extract_table(
        "<table><tr><td colspan='3'>Valves</td></tr><tr><td>A1</td><td>Valve</td><td>10.00</td></tr></table>"
    )
    assert len(records) == 1 and "section heading 'Valves'" in extractor.warnings[0]


def test_file_with_utf8_bom_is_read(tmp_path):
    path = tmp_path / "bom.html"
    path.write_bytes(b"\xef\xbb\xbf" + GOOD.encode())
    assert len(run_scan_workflow(str(path), _cfg(tmp_path))["records"]) == 4


# ---------------------------------------------------------------------------
# Price arithmetic is exact
# ---------------------------------------------------------------------------

def _delta(previous, current):
    diff = compute_detailed_diff(
        _records([("A1", {"price": current})]), _records([("A1", {"price": previous})]), price_fields=["price"]
    )
    return diff["rows"][0]["price_deltas"]["price"]


def test_price_delta_is_exact_decimal_and_percent_rounds_half_up():
    assert _delta("0.20", "0.30")["delta"] == "0.10"  # 0.30 - 0.20 is 0.09999999999999998 in float
    assert _delta("1000", "1010.05")["percent"] == 1.01  # 1.005 %: float round() gives 1.0
    assert _delta("3", "4")["percent"] == 33.33
    assert _delta("14.90", "16.90")["percent"] == 13.42
    assert _delta("0", "5")["percent"] is None  # no percentage from a zero base


def test_round_prices_are_stored_in_plain_notation_and_match_old_snapshots():
    cfg = PlumbScoutConfig.from_dict({})
    records = extract_for_snapshot("<table><tr><td>A1</td><td>20.00</td></tr><tr><td>A2</td><td>1,500.00</td></tr></table>", cfg)
    assert [r["data"]["price"] for r in records] == ["20", "1500"]
    # 1.1.0 wrote these as "2E+1" / "1.5E+3": upgrading must not show every round price as changed.
    legacy = _records([("A1", {"sku": "A1", "price": "2E+1"}), ("A2", {"sku": "A2", "price": "1.5E+3"})])
    assert compute_detailed_diff(records, legacy, price_fields=["price"])["counts"]["changed"] == 0
    assert _canonical(Decimal("20.00")) == "20"


# ---------------------------------------------------------------------------
# Network safety
# ---------------------------------------------------------------------------

def _retriever(host, **extra):
    retriever = Retriever(RetrievalConfig(allowlist={host}, pacing_delay=0, **extra))

    def never(*args, **kwargs):
        raise AssertionError("a request was sent to a blocked host")

    retriever._opener.open = never
    return retriever


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "10.0.0.5", "192.168.1.10", "169.254.169.254", "[::1]", "0.0.0.0"])
def test_private_and_metadata_addresses_are_refused_even_when_allowlisted(host):
    bare = host.strip("[]")
    with pytest.raises(RetrievalError, match="non-public address"):
        _retriever(bare).fetch(f"http://{host}/latest/meta-data/")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://a.com/x", "gopher://a.com/", "javascript:alert(1)"])
def test_non_http_schemes_are_refused(url):
    with pytest.raises(RetrievalError, match="Unsupported protocol"):
        _retriever("a.com").fetch(url)


def test_redirect_to_private_address_is_refused_before_any_request():
    retriever = _retriever("10.0.0.5")
    with pytest.raises(RetrievalError, match="non-public address"):
        retriever._redirect_handler.redirect_request(None, None, 302, "Found", {}, "http://10.0.0.5/admin")
    with pytest.raises(RetrievalError, match="Unsupported protocol"):
        retriever._redirect_handler.redirect_request(None, None, 302, "Found", {}, "file:///etc/passwd")


def test_live_redirect_to_a_host_outside_the_allowlist_is_not_followed(tmp_path):
    hits = []
    with _Server(lambda h: (hits.append(1), _send(h, GOOD.encode()))) as target:
        elsewhere = target.url.replace("127.0.0.1", "localhost")
        with _Server(lambda h: _send(h, b"", status=302, headers=[("Location", elsewhere)])) as server:
            with pytest.raises(RetrievalError, match="non-allowed domain"):
                run_scan_workflow(server.url, _local_cfg(tmp_path), refresh=True)
    assert hits == []


def test_response_size_limit(tmp_path):
    with _Server(lambda h: _send(h, b"<table>" + b"x" * 5000)) as server:
        with pytest.raises(RetrievalError, match="larger than 1000 bytes"):
            run_scan_workflow(server.url, _local_cfg(tmp_path, max_response_bytes=1000), refresh=True)


def test_unknown_charset_from_server_does_not_crash(tmp_path):
    with _Server(lambda h: _send(h, GOOD.encode(), content_type="text/html; charset=not-a-charset")) as server:
        assert len(run_scan_workflow(server.url, _local_cfg(tmp_path), refresh=True)["records"]) == 4


@pytest.mark.parametrize("key, value", [("timeout", 0), ("timeout", "30"), ("max_response_bytes", -1), ("timeout", True)])
def test_retrieval_limits_are_validated(key, value):
    with pytest.raises(ConfigValidationError):
        PlumbScoutConfig.from_dict({key: value})


def test_urls_are_redacted_before_logging_or_notifying():
    secret = "https://user:hunter2@supplier.example/prices?token=SECRET#frag"
    assert redact_url(secret) == "https://supplier.example/prices"
    payload = json.dumps(build_webhook_payload(secret, {"counts": {}}, []))
    assert "hunter2" not in payload and "SECRET" not in payload


@pytest.mark.parametrize("url", [
    "https://127.0.0.1/hook", "https://10.1.2.3/hook", "https://169.254.169.254/latest", "https://localhost/hook",
])
def test_webhook_to_private_address_is_refused(url):
    with pytest.raises(ValueError, match="Webhook refused"):
        post_webhook(url, {"text": "x"})


@pytest.mark.parametrize("url", ["https://hooks.example.com@10.0.0.1/x", "http://example.com/x", "file:///etc/passwd", "https://"])
def test_webhook_url_validation_rejects_tricks(url):
    with pytest.raises(ValueError):
        validate_webhook_url(url)


def test_webhook_redirect_is_not_followed():
    hits = []
    with _Server(lambda h: (hits.append(1), _send(h, b"ok"))) as internal:
        with _Server(lambda h: _send(h, b"", status=307, headers=[("Location", internal.url)])) as hook:
            with pytest.raises(OSError, match="redirects are not followed"):
                post_webhook(hook.url, {"text": "x"})
    assert hits == []


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------

HOSTILE = '=HYPERLINK("http://evil.example","x")'


def _hostile_diff():
    old = _records([("A1", {"sku": "A1", "name": "Valve", "price": "10"})])
    new = _records([
        ("A1", {"sku": "A1", "name": "<script>alert(1)</script>", "price": "11"}),
        (HOSTILE, {"sku": HOSTILE, "name": "@SUM(A1)", "price": "1"}),
    ])
    return compute_detailed_diff(new, old, price_fields=["price"])


def test_csv_export_neutralises_formula_cells():
    rows = list(csv.reader(io.StringIO(export_diff_csv(_hostile_diff()))))
    for row in rows[1:]:
        for cell in row[:5]:  # text columns; the last two are numbers we computed
            assert not cell.startswith(("=", "+", "-", "@")), cell
    assert rows[2][1] == "'" + HOSTILE


def test_html_report_escapes_scraped_text():
    report = export_diff_html(_hostile_diff(), title="<img src=x onerror=alert(1)>")
    assert "<script>" not in report and "<img" not in report
    assert "&lt;script&gt;" in report


# ---------------------------------------------------------------------------
# CLI: diff, demo, watch
# ---------------------------------------------------------------------------

def test_cli_diff_compares_two_files_without_touching_history(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    old = _page(tmp_path, "old.html", GOOD)
    new = _page(tmp_path, "new.html", GOOD.replace("10.00", "12.00"))

    assert main(["diff", old, new, "--report", "out.txt", "--fail-on-alert"]) == 1
    out = capsys.readouterr()
    assert "CHANGED  A1  price 10.00 -> 12.00 (+2.00, +20.00%)" in out.out
    assert "A1.price increased by +20.00%" in out.err
    assert (tmp_path / "out.txt").read_text(encoding="utf-8").startswith("1 changed, 0 added, 0 removed")
    assert not (tmp_path / ".history").exists()


def test_cli_demo_runs_offline_end_to_end(tmp_path, capsys):
    out_dir = tmp_path / "demo"
    assert main(["demo", "--out", str(out_dir)]) == 0
    out = capsys.readouterr().out

    assert "CHANGED  VALVE-15  price 14.90 -> 16.90 (+2.00, +13.42%)" in out
    assert "[CRITICAL] VALVE-15.price increased by +13.42%" in out
    assert "[WARNING] TRV-01.price dropped by -20.36%" in out
    assert "[CRITICAL] PIPE-22: price_currency changed from EUR to USD" in out
    assert "[WARNING] TEE-22: price is no longer listed" in out
    assert "1 item(s) removed (threshold: >= 1): FLUX-250" in out
    assert "PIPE-15.price" not in out.split("alert(s)")[1], "a 1.83% rise is below the 5% threshold"
    assert "Scan rejected" in out and "nothing was reported as removed" in out
    for name in ("report.html", "report.csv", "report.md", "report.json", "report.txt", "webhook-payload.json",
                 "supplier-last-week.html", "supplier-this-week.html"):
        assert (out_dir / name).stat().st_size > 0
    assert json.loads((out_dir / "report.json").read_text(encoding="utf-8"))["counts"] == {
        "added": 1, "changed": 6, "removed": 1, "unchanged": 3, "total": 10,
    }


def test_cli_watch_always_fetches_the_live_page(tmp_path, monkeypatch):
    seen = {}

    def fake_run_watch(source, cfg, rules, **kwargs):
        seen.update(kwargs)
        return []

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("plumbscout.scheduler.run_watch", fake_run_watch)
    assert main(["watch", "https://supplier.example/prices", "--max-runs", "1"]) == 0
    assert seen["refresh"] is True and seen["offline"] is False
    assert main(["watch", "https://supplier.example/prices", "--max-runs", "1", "--offline"]) == 0
    assert seen["refresh"] is False


def test_config_round_trip_keeps_retrieval_limits():
    from plumbscout.diff_service import config_to_dict

    cfg = PlumbScoutConfig.from_dict({"timeout": 5, "max_response_bytes": 2048, "allow_private_hosts": True})
    again = PlumbScoutConfig.from_dict(config_to_dict(cfg))
    assert again.retrieval.limits() == {"timeout": 5, "max_response_bytes": 2048, "allow_private_hosts": True}
