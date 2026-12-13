"""Regression tests for the independent review of PR #12. Each one failed before its fix."""

import time
from decimal import Decimal

import pytest

from plumbscout.alerts import AlertRules, evaluate_diff_alerts
from plumbscout.config import ConfigValidationError, PlumbScoutConfig
from plumbscout.diff_service import config_to_dict, export_diff_text, run_scan_workflow
from plumbscout.extraction import parse_html_table, parse_price
from plumbscout.retrieval import RetrievalError, assert_public_host
from plumbscout.scheduler import run_watch, scan_once
from plumbscout.diff_service import compute_detailed_diff
from plumbscout.snapshot import SnapshotHistory

from test_mvp_hardening import GOOD, _cfg, _local_cfg, _page, _Server, _send


def _catalogue(rows):
    return "<table>" + "".join(f"<tr><td>{sku}</td><td>{price}</td></tr>" for sku, price in rows) + "</table>"


TEN = [(f"S{n}", f"{n}.50") for n in range(1, 11)]


# ---------------------------------------------------------------------------
# 1. Page structure must not silently lose rows
# ---------------------------------------------------------------------------

def test_nested_table_in_a_cell_does_not_drop_the_rows_after_it(tmp_path):
    cfg = _cfg(tmp_path)
    run_scan_workflow(_page(tmp_path, "before.html", _catalogue(TEN)), cfg)
    badge = "8.50<table><tr><td>SALE</td></tr></table>"
    rows = [(sku, badge if sku == "S8" else price) for sku, price in TEN]

    result = run_scan_workflow(_page(tmp_path, "after.html", _catalogue(rows)), cfg)

    assert len(result["records"]) == 10
    assert result["diff"]["counts"] == {"added": 0, "changed": 0, "removed": 0, "unchanged": 10, "total": 10}


@pytest.mark.parametrize("html", [
    "<table><tr><td>A<td>1<tr><td>B<td>2</table>",  # optional end tags omitted
    "<table><thead><tr><th>SKU<th>Price<tbody><tr><td>A<td>1<tr><td>B<td>2</table>",
    "<table><tbody><tr><td>A</td><td>1</td></tr></tbody><tbody><tr><td>B</td><td>2</td></tr></tbody></table>",
    "<table><tr><td>A</td><td>1</td></tr></table><table><tr><td>B</td><td>2</td></tr></table>",
    "<table><tr><td><table><tr><td>x</td></tr></table>A</td><td>1</td></tr><tr><td>B</td><td>2</td></tr></table>",
])
def test_table_parser_keeps_every_top_level_row(html):
    assert parse_html_table(html) == [["A", "1"], ["B", "2"]]


def test_a_product_row_that_became_unreadable_is_flagged_with_its_removal(tmp_path):
    cfg = _cfg(tmp_path, schema={"sku": "str", "name": "str", "price": "decimal"})
    heading = "<tr><td colspan='3'>Valves</td></tr>"
    rows = [f"<tr><td>S{n}</td><td>Item {n}</td><td>{n}.00</td></tr>" for n in range(1, 11)]
    run_scan_workflow(_page(tmp_path, "a.html", f"<table>{heading}{''.join(rows)}</table>"), cfg)

    rows[7] = "<tr><td colspan='3'>S8 Item 8 call for price</td></tr>"
    result = run_scan_workflow(_page(tmp_path, "b.html", f"<table>{heading}{''.join(rows)}</table>"), cfg)

    assert result["diff"]["removed"] == ["S8"]
    assert len(result["diff"]["extraction_warnings"]) == 2
    alerts = evaluate_diff_alerts(result["diff"], AlertRules(max_removed_count=None))
    assert [a.rule for a in alerts] == ["rows_skipped"]
    assert "may be those rows, not real delistings" in alerts[0].message
    assert "WARNING  Row 9 skipped" in export_diff_text(result["diff"])


def test_stable_section_headings_do_not_raise_the_skipped_rows_alert(tmp_path):
    cfg = _cfg(tmp_path, schema={"sku": "str", "name": "str", "price": "decimal"})
    heading = "<tr><td colspan='3'>Valves</td></tr>"
    rows = [f"<tr><td>S{n}</td><td>Item {n}</td><td>{n}.00</td></tr>" for n in range(1, 11)]
    run_scan_workflow(_page(tmp_path, "a.html", f"<table>{heading}{''.join(rows)}</table>"), cfg)
    result = run_scan_workflow(_page(tmp_path, "b.html", f"<table>{heading}{''.join(rows[:9])}</table>"), cfg)

    assert result["diff"]["removed"] == ["S10"] and result["diff"]["extraction_warnings"] == []
    assert [a.rule for a in evaluate_diff_alerts(result["diff"], AlertRules())] == ["max_removed_count"]


# ---------------------------------------------------------------------------
# 2. A SKU that looks like scientific notation stays text
# ---------------------------------------------------------------------------

def test_sku_shaped_like_scientific_notation_is_stable(tmp_path):
    cfg = _cfg(tmp_path)
    page = _page(tmp_path, "a.html", _catalogue([("1E+5", "10.00"), ("2E+1", "20.00"), ("A3", "5.00")]))
    run_scan_workflow(page, cfg)
    second = run_scan_workflow(page, cfg)

    assert second["diff"]["counts"] == {"added": 0, "changed": 0, "removed": 0, "unchanged": 3, "total": 3}
    assert SnapshotHistory(cfg.snapshot).latest_snapshot()["records"][0]["data"]["sku"] == "1E+5"


def test_legacy_price_notation_is_still_understood_for_price_fields_only():
    old = [{"unique_key": "1E+5", "data": {"sku": "1E+5", "price": "2E+1"}}]
    new = [{"unique_key": "1E+5", "data": {"sku": "1E+5", "price": "20"}}]
    assert compute_detailed_diff(new, old, ["price"])["counts"]["changed"] == 0
    assert compute_detailed_diff(new, old)["changed"] == ["1E+5"], "without price_fields nothing is rewritten"


# ---------------------------------------------------------------------------
# 3. Number formats and currencies
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text, separator, amount", [
    ("0,125", None, "0.125"),
    ("0,500", None, "0.500"),
    ("1,299", None, "1299"),
    ("1.049", ",", "1049"),
    ("1.049,50", ",", "1049.50"),
    ("0,125", ",", "0.125"),
    ("1,299", ".", "1299"),
    ("1,299.50", ".", "1299.50"),
    ("24.00", ".", "24.00"),
])
def test_parse_price_separators(text, separator, amount):
    assert parse_price(text, separator) == (Decimal(amount), None)


@pytest.mark.parametrize("text, separator", [
    ("12.50 net", None), ("9.99 pcs", None), ("ABC 12", None),  # not currencies
    ("12.50", ","), ("1.2.3", ","), ("12,50", "."), ("1,2,3", "."),  # contradict the configured separator
])
def test_parse_price_refuses_non_currencies_and_contradictions(text, separator):
    with pytest.raises(ValueError):
        parse_price(text, separator)


def test_decimal_separator_config_end_to_end(tmp_path):
    german = _catalogue([("A1", "1.049"), ("A2", "0,125 EUR")])
    cfg = _cfg(tmp_path, decimal_separator=",")
    records = run_scan_workflow(_page(tmp_path, "de.html", german), cfg)["records"]
    assert [r["data"]["price"] for r in records] == ["1049", "0.125"]
    assert PlumbScoutConfig.from_dict(config_to_dict(cfg)).extraction.decimal_separator == ","
    with pytest.raises(ConfigValidationError):
        PlumbScoutConfig.from_dict({"decimal_separator": ";"})


# ---------------------------------------------------------------------------
# 4. A bad webhook or report path must not stop the watch
# ---------------------------------------------------------------------------

def _garbage(handler):
    handler.wfile.write(b"this is not http\r\n\r\n")


def test_malformed_webhook_response_is_logged_and_the_watch_continues(tmp_path):
    cfg = _cfg(tmp_path)
    page = _page(tmp_path, "a.html", GOOD)
    with _Server(_garbage) as hook:
        runs = run_watch(page, cfg, AlertRules(), interval=0, max_runs=3, sleep=lambda s: None,
                         webhook_url=hook.url, notify_on="always")
    assert [r.ok for r in runs] == [True, True, True]
    assert all("webhook failed" in r.error and not r.notified for r in runs)


def test_unwritable_report_is_logged_and_the_scan_still_counts(tmp_path):
    run = scan_once(_page(tmp_path, "a.html", GOOD), _cfg(tmp_path), AlertRules(), report_path=tmp_path)  # a folder
    assert run.ok is True and run.snapshot_id
    assert "report not written" in run.error


# ---------------------------------------------------------------------------
# 5. A watch that starts failing says so once, and says when it recovers
# ---------------------------------------------------------------------------

def test_failing_watch_notifies_on_first_failure_and_on_recovery(tmp_path):
    import json

    posts = []

    def capture(handler):
        posts.append(json.loads(handler.body))
        _send(handler, b"ok")

    cfg = _cfg(tmp_path)
    page = tmp_path / "live.html"
    pages = iter([GOOD, "<html>maintenance</html>", "<html>maintenance</html>", "<html>maintenance</html>", GOOD])
    page.write_text(next(pages), encoding="utf-8")

    with _Server(capture) as hook:
        runs = run_watch(str(page), cfg, AlertRules(), interval=0, max_runs=5,
                         sleep=lambda s: page.write_text(next(pages), encoding="utf-8"),
                         webhook_url=hook.url, notify_on="alerts")

    assert [r.ok for r in runs] == [True, False, False, False, True]
    assert [p["status"] for p in posts] == ["failed", "recovered"], "one message per transition, not per interval"
    assert "No table rows" in posts[0]["error"] and "FAILED" in posts[0]["text"]
    assert [r.notified for r in runs] == [False, True, False, False, False]
    # Failed runs store nothing; the recovered page is identical, so it is not stored twice.
    assert len(SnapshotHistory(cfg.snapshot).list_snapshots()) == 1
    assert runs[-1].snapshot_id == runs[0].snapshot_id


# ---------------------------------------------------------------------------
# 6. Total download deadline
# ---------------------------------------------------------------------------

def test_trickling_server_hits_the_total_deadline(tmp_path):
    def trickle(handler):
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html")
        handler.end_headers()
        try:
            for _ in range(60):  # one byte every 0.1 s: each read is well inside the socket timeout
                handler.wfile.write(b"x")
                handler.wfile.flush()
                time.sleep(0.1)
        except OSError:
            pass

    started = time.monotonic()
    with _Server(trickle) as server:
        with pytest.raises(RetrievalError, match="did not finish within 0.5 seconds"):
            run_scan_workflow(server.url, _local_cfg(tmp_path, timeout=0.5), refresh=True)
    assert time.monotonic() - started < 4


# ---------------------------------------------------------------------------
# 7. IPv6 forms that carry a private IPv4 address
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("host", [
    "2002:a00:1::",          # 6to4 of 10.0.0.1
    "2002:7f00:1::",         # 6to4 of 127.0.0.1
    "64:ff9b::a9fe:a9fe",    # NAT64 of 169.254.169.254
    "::10.0.0.1",            # IPv4-compatible
    "::ffff:192.168.1.1",    # IPv4-mapped
])
def test_ipv6_wrapped_private_addresses_are_refused(host):
    with pytest.raises(RetrievalError, match="non-public address"):
        assert_public_host(host, 80)


def test_public_ipv6_is_still_allowed():
    assert_public_host("2606:4700:4700::1111", 443)
