"""Regression tests for the strict review (PS-01 to PS-37): one test per non-trivial fix."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from plumbscout import cli
from plumbscout.alerts import AlertRules, evaluate_diff_alerts
from plumbscout.config import ConfigValidationError, PlumbScoutConfig, config_to_dict, load_config
from plumbscout.diff_service import export_diff_markdown, run_scan_workflow
from plumbscout.retrieval import decode_html
from plumbscout.extraction import Extractor, ValidationError, parse_html_table, parse_price
from plumbscout.retrieval import Retriever, RetrievalError
from plumbscout.scheduler import build_status_payload, build_webhook_payload, run_watch
from plumbscout.alerts import AlertViolation
from plumbscout.snapshot import LATEST_POINTER, SnapshotHistory

SCHEMA = {"sku": "str", "name": "str", "price": "decimal"}


def _cfg(tmp_path: Path, **extra) -> PlumbScoutConfig:
    return PlumbScoutConfig.from_dict({
        "schema": SCHEMA, "required_fields": ["sku", "price"], "price_fields": ["price"],
        "unique_key_fields": ["sku"], "history_dir": str(tmp_path / "history"), **extra,
    })


def _rows(*rows) -> str:
    return "".join(f"<tr><td>{s}</td><td>{n}</td><td>{p}</td></tr>" for s, n, p in rows)


def _extract(html: str, **extra):
    cfg = PlumbScoutConfig.from_dict({"schema": SCHEMA, "required_fields": ["sku", "price"],
                                      "price_fields": ["price"], "unique_key_fields": ["sku"], **extra})
    ex = Extractor(cfg.extraction)
    return ex.extract_table(html), ex


def _extract_default(html: str):
    ex = Extractor(PlumbScoutConfig.from_dict({}).extraction)
    return ex.extract_table(html), ex


def _run_cli(*args, cwd: Path, env_extra=None):
    env = {**os.environ, **(env_extra or {})}
    env.pop("PYTHONUTF8", None)
    return subprocess.run([sys.executable, "-m", "plumbscout", *args], cwd=cwd, env=env,
                          capture_output=True, check=False)


# PS-01 -------------------------------------------------------------------------------------

def test_scan_with_cp1252_console_writes_report_and_alerts_before_printing(tmp_path):
    (tmp_path / "c.json").write_text(json.dumps({"schema": SCHEMA, "required_fields": ["sku", "price"],
                                                 "price_fields": ["price"], "unique_key_fields": ["sku"]}))
    (tmp_path / "a.html").write_text(f"<table>{_rows(('A1', 'Pipe', '10.00'))}</table>", encoding="utf-8")
    (tmp_path / "b.html").write_text(
        f"<table>{_rows(('A1', 'Pipe', '12.00'), ('A3', 'Elbow → ⅛ 管', '5.00'))}</table>", encoding="utf-8")
    cp1252 = {"PYTHONIOENCODING": "cp1252"}
    assert _run_cli("scan", "a.html", "--config", "c.json", cwd=tmp_path, env_extra=cp1252).returncode == 0
    done = _run_cli("scan", "b.html", "--config", "c.json", "--report", "rep.md", "--max-rise", "5",
                    "--fail-on-alert", cwd=tmp_path, env_extra=cp1252)
    assert done.returncode == 1, done.stderr  # the alert, not a crash
    assert (tmp_path / "rep.md").is_file()
    assert b"A1.price increased" in done.stderr


# PS-02 / PS-03 / PS-18 ---------------------------------------------------------------------

def test_td_header_row_is_skipped_with_a_warning():
    records, ex = _extract(f"<table><tr><td><b>SKU</b></td><td>Name</td><td>Price</td></tr>"
                           f"{_rows(('A1', 'Pipe', '1.00'))}</table>")
    assert [r["sku"] for r in records] == ["A1"]
    assert "header row" in ex.warnings[0] and ex.unreadable == ex.warnings[:1]


def test_catalogue_nested_in_a_layout_table_is_found():
    html = ("<table><tr><td>Menu</td><td><table>"
            f"{_rows(('A1', 'Pipe', '1.00'), ('A2', 'Valve', '2.00'))}"
            "</table></td></tr></table>")
    records, ex = _extract(html)
    assert [r["sku"] for r in records] == ["A1", "A2"]  # the 2-cell layout table is too narrow to compete


def test_navigation_table_before_the_catalogue_is_skipped_and_table_index_picks_one():
    html = (f"<table><tr><td>About</td><td>Contact</td><td>Shop</td></tr></table>"
            f"<table>{_rows(('A1', 'Pipe', '1.00'))}</table>")
    assert [r["sku"] for r in _extract(html)[0]] == ["A1"]
    assert [r["sku"] for r in _extract(html, table_index=1)[0]] == ["A1"]
    with pytest.raises(ValidationError, match="No product rows"):
        _extract(html, table_index=0)


def test_no_matching_table_names_the_table_and_the_option():
    html = ("<table><tr><td>a</td><td>b</td><td>x</td></tr></table>"
            "<table><tr><td>c</td><td>d</td><td>y</td></tr><tr><td>e</td><td>f</td><td>z</td></tr></table>")
    with pytest.raises(ValidationError, match="2 tables and none matched.*set table_index"):
        _extract(html)


def test_cell_whitespace_and_br_are_normalised():
    assert parse_html_table("<table><tr><td>Widget\n   B</td><td>A<br>B</td></tr></table>") == [["Widget B", "A B"]]


# PS-04 -------------------------------------------------------------------------------------

@pytest.mark.parametrize("content", ['{"pacing_delay": -1}', "{oops", '{"schema": ["sku"]}'])
def test_config_errors_exit_2_not_the_alert_code(tmp_path, content):
    (tmp_path / "bad.json").write_text(content)
    (tmp_path / "a.html").write_text(f"<table>{_rows(('A1', 'Pipe', '1.00'))}</table>")
    assert cli.main(["scan", str(tmp_path / "a.html"), "--config", str(tmp_path / "bad.json")]) == 2


# PS-05 -------------------------------------------------------------------------------------

def test_relative_history_dir_follows_the_config_file_not_the_cwd(tmp_path, monkeypatch):
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    (cfg_dir / "scout.json").write_text(json.dumps({"history_dir": ".history", "cache_dir": "c"}))
    monkeypatch.chdir(tmp_path)
    cfg = load_config(cfg_dir / "scout.json")
    assert cfg.snapshot.history_dir == (cfg_dir / ".history").resolve()
    assert cfg.retrieval.cache_dir == (cfg_dir / "c").resolve()


# PS-06 -------------------------------------------------------------------------------------

def test_unchanged_scan_is_not_stored_and_history_is_pruned(tmp_path):
    page = tmp_path / "p.html"
    cfg = _cfg(tmp_path, keep_snapshots=2)
    page.write_text(f"<table>{_rows(('A1', 'Pipe', '1.00'))}</table>")
    first = run_scan_workflow(str(page), cfg)
    again = run_scan_workflow(str(page), cfg)
    assert again["unchanged"] and again["snapshot_id"] == first["snapshot_id"]
    assert len(SnapshotHistory(cfg.snapshot).list_snapshots()) == 1
    for price in ("2.00", "3.00", "4.00"):
        page.write_text(f"<table>{_rows(('A1', 'Pipe', price))}</table>")
        last = run_scan_workflow(str(page), cfg)
    history = SnapshotHistory(cfg.snapshot)
    assert len(history.list_snapshots()) == 2
    assert history.latest_snapshot()["id"] == last["snapshot_id"]


def test_latest_snapshot_uses_the_pointer_and_falls_back_without_it(tmp_path):
    history = SnapshotHistory(_cfg(tmp_path).snapshot)
    ids = [history.save_snapshot([{"unique_key": "A", "data": {"price": str(n)}}]) for n in range(3)]
    assert (tmp_path / "history" / LATEST_POINTER).read_text().strip() == ids[-1]
    (tmp_path / "history" / LATEST_POINTER).unlink()
    assert history.latest_snapshot()["id"] == ids[-1]


# PS-07 -------------------------------------------------------------------------------------

def test_allowlist_entries_are_normalised():
    cfg = PlumbScoutConfig.from_dict({"allowlist": ["Example.com", "https://shop.example/x", "b.example/"]})
    assert cfg.retrieval.allowlist == {"example.com", "shop.example", "b.example"}
    with pytest.raises(ConfigValidationError, match="not a domain"):
        PlumbScoutConfig.from_dict({"allowlist": ["not a host"]})


# PS-08 -------------------------------------------------------------------------------------

def test_cli_scan_fetches_live_unless_offline(tmp_path, monkeypatch):
    seen = []

    def fake(source, cfg, **kwargs):
        seen.append(kwargs)
        raise RetrievalError("stop")

    monkeypatch.setattr(cli, "run_scan_workflow", fake)
    cli.main(["scan", "https://a.example/x"])
    cli.main(["scan", "https://a.example/x", "--offline"])
    assert [k["refresh"] for k in seen] == [True, False]


# PS-09 / PS-24 -----------------------------------------------------------------------------

def test_config_round_trip_keeps_alerts_and_unknown_keys():
    raw = {"alerts": {"max_price_increase_pct": 3}, "note": "supplier A"}
    flat = config_to_dict(PlumbScoutConfig.from_dict(raw))
    assert flat["alerts"] == {"max_price_increase_pct": 3} and flat["note"] == "supplier A"


# PS-10 -------------------------------------------------------------------------------------

def test_webhook_text_cannot_ping_a_channel():
    alert = AlertViolation("critical", "max_removed_count", "1 item(s) removed: @everyone, <!channel>")
    payload = build_webhook_payload("x.html", {"counts": {"removed": 1}}, [alert])
    assert "@everyone" not in payload["text"] and "<!channel>" not in payload["text"]
    assert "&lt;!channel&gt;" in payload["text"]
    assert payload["allowed_mentions"] == {"parse": []}
    assert build_status_payload("x", "failed", "<@&123>")["allowed_mentions"] == {"parse": []}


# PS-12 / PS-13 -----------------------------------------------------------------------------

@pytest.mark.parametrize("bad", [
    {"schema": ["sku"]}, {"required_fields": "sku"}, {"max_redirects": True},
    {"pacing_delay": True}, {"history_dir": 5}, {"table_index": -1}, {"keep_snapshots": "x"},
])
def test_config_types_are_validated(bad):
    with pytest.raises(ConfigValidationError):
        PlumbScoutConfig.from_dict(bad)


@pytest.mark.parametrize("bad", [{"enabled": "false"}, {"max_price_increase_pct": -5}, {"max_removed_count": "abc"}])
def test_invalid_alert_rules_are_rejected_not_weakened(bad):
    with pytest.raises(ConfigValidationError):
        AlertRules.from_dict(bad)


# PS-16 -------------------------------------------------------------------------------------

def test_non_utf8_saved_page_is_decoded():
    page = '<meta charset="iso-8859-1"><table><tr><td>Caf\xe9</td></tr></table>'.encode("latin-1")
    assert decode_html(page) == ('<meta charset="iso-8859-1"><table><tr><td>Café</td></tr></table>', None)
    text, warning = decode_html(b"Caf\xe9 \x80")
    assert text == "Café €" and "Windows-1252" in warning


# PS-17 -------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("R$ 10,00", ("10.00", "BRL")), ("C$5.00", ("5.00", "CAD")), ("US$ 5", ("5", "USD")),
    ("CHF 5.-", ("5", "CHF")), ("5,-", ("5", None)), ("-0", ("0", None)),
])
def test_more_price_formats(text, expected):
    amount, currency = parse_price(text)
    assert (str(amount), currency) == expected


def test_int_price_fields_get_currency_handling():
    cfg = PlumbScoutConfig.from_dict({"schema": {"sku": "str", "price": "int"}})
    records = Extractor(cfg.extraction).extract_table("<table><tr><td>A</td><td>€1,299</td></tr></table>")
    assert records[0]["price"] == 1299 and records[0]["price_currency"] == "EUR"


# PS-19 -------------------------------------------------------------------------------------

def test_every_price_changing_at_once_raises_an_alert(tmp_path):
    page = tmp_path / "p.html"
    cfg = _cfg(tmp_path)
    page.write_text(f"<table>{_rows(*[(s, s, '1.00') for s in 'ABCDEF'])}</table>")
    run_scan_workflow(str(page), cfg)
    page.write_text(f"<table>{_rows(*[(s, s, '9.00' if s in 'ABCD' else '1.00') for s in 'ABCDEF'])}</table>")
    diff = run_scan_workflow(str(page), cfg)["diff"]
    rules = [v.rule for v in evaluate_diff_alerts(diff, AlertRules(enabled=True, max_price_increase_pct=None))]
    assert "mass_price_change" in rules


def test_a_small_catalogue_repricing_is_not_a_mass_price_change(tmp_path):
    # Watching two products: both repricing by 1% is a price update, not a shifted column mapping.
    page = tmp_path / "p.html"
    cfg = _cfg(tmp_path)
    page.write_text(f"<table>{_rows(('A', 'a', '1.00'), ('B', 'b', '2.00'))}</table>")
    run_scan_workflow(str(page), cfg)
    page.write_text(f"<table>{_rows(('A', 'a', '1.01'), ('B', 'b', '2.02'))}</table>")
    diff = run_scan_workflow(str(page), cfg)["diff"]
    assert "mass_price_change" not in diff
    assert evaluate_diff_alerts(diff, AlertRules(enabled=True, max_price_increase_pct=50)) == []


# PS-20 -------------------------------------------------------------------------------------

def test_cached_url_is_redacted():
    from plumbscout.retrieval import redact_url
    assert redact_url("https://u:p@a.example/p?token=1") == "https://a.example/p"


def test_https_to_http_redirect_is_refused(tmp_path):
    r = Retriever(PlumbScoutConfig.from_dict({"allowlist": ["a.example"]}).retrieval)

    class Req:
        full_url = "https://a.example/list"

    with pytest.raises(RetrievalError, match="https to plain http"):
        r._redirect_handler.redirect_request(Req(), None, 302, "Found", {}, "http://a.example/list")
    assert r._redirect_handler.max_redirections > r.config.max_redirects


# PS-21 -------------------------------------------------------------------------------------

def test_cache_command_needs_a_flag_and_compare_rejects_bad_snapshots(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["cache"]) == 2
    assert not (tmp_path / ".cache").exists()  # no directory is created as a side effect
    fixture = tmp_path / "f.json"
    fixture.write_text(json.dumps({"table": "<table><tr><td>A</td><td>1</td></tr></table>"}))
    prev = tmp_path / "prev.json"
    prev.write_text("[1, 2]")
    assert cli.main(["compare", str(fixture), "--previous", str(prev)]) == 2


# PS-26 -------------------------------------------------------------------------------------

def test_unbounded_watch_keeps_only_the_last_run(tmp_path):
    page = tmp_path / "p.html"
    page.write_text(f"<table>{_rows(('A', 'a', '1.00'))}</table>")
    calls = {"n": 0}

    def sleep(_):
        calls["n"] += 1
        if calls["n"] >= 3:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_watch(str(page), _cfg(tmp_path), AlertRules(), interval=0, sleep=sleep)
    # bounded runs still return every run
    assert len(run_watch(str(page), _cfg(tmp_path), AlertRules(), interval=0, max_runs=2, sleep=lambda s: None)) == 2


# PS-27 -------------------------------------------------------------------------------------

def test_markdown_report_neutralises_links_and_images():
    diff = {"counts": {"added": 1}, "rows": [{
        "status": "added", "unique_key": "[click](https://evil) ![](https://t/x.png)",
        "current_data": {"name": "`x`"}, "changed_fields": [],
    }]}
    md = export_diff_markdown(diff)
    assert "](https://evil)" not in md and "![](" not in md
    assert "\\[click\\]\\(https:​//evil\\)" in md


# PS-37 -------------------------------------------------------------------------------------

def test_history_json_keeps_snapshot_identity(tmp_path):
    history = SnapshotHistory(_cfg(tmp_path).snapshot)
    first = history.save_snapshot([{"unique_key": "A", "data": {"price": "1"}}])
    exported = json.loads(history.export_json())
    assert exported[0]["id"] == first and exported[0]["records"][0]["unique_key"] == "A"


# Review of the fixes ------------------------------------------------------------------------

def test_f1_nested_badge_table_is_not_a_product_and_extra_tables_are_flagged():
    badge = ("<table><tr><td>A1<table><tr><td>SALE</td><td>5</td></tr></table></td><td>10.00</td></tr>"
             "<tr><td>B2</td><td>20</td></tr></table>")
    records, _ex = _extract_default(badge)
    assert [r["sku"] for r in records] == ["A1", "B2"]
    cat = "<table><tr><td>A1</td><td>10.00</td></tr></table>"
    records, ex = _extract_default(cat + "<table><tr><td>Shipping</td><td>5.00</td></tr></table>")
    assert [r["sku"] for r in records] == ["A1", "Shipping"]
    assert any("table_index" in w for w in ex.warnings)


def test_f7_first_row_priced_poa_is_reported_as_unreadable():
    records, ex = _extract_default("<table><tr><td>A1</td><td>POA</td></tr><tr><td>B2</td><td>20.00</td></tr></table>")
    assert [r["sku"] for r in records] == ["B2"]
    assert len(ex.unreadable) == 1 and "A1" in ex.unreadable[0]


def test_f6_bare_urls_in_markdown_do_not_autolink():
    from plumbscout.diff_service import _md_escape
    out = _md_escape("see https://evil.example/x and www.evil.example and http://a.b")
    assert "://" not in out and "www." not in out and out.count("​") == 3


def test_f10_legacy_cwd_history_is_pointed_out(tmp_path, monkeypatch, capsys):
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "scout.json").write_text("{}")
    (tmp_path / ".history").mkdir()
    (tmp_path / ".history" / "x.json").write_text('{"id": "x", "records": []}')
    monkeypatch.chdir(tmp_path)
    cli._config_from_args(argparse.Namespace(config=tmp_path / "cfg" / "scout.json"), scanning=True)
    assert "older version" in capsys.readouterr().err


def test_demo_failure_exits_3_not_1(tmp_path, monkeypatch):
    # 1 means "an alert fired"; a bundled demo whose safety net failed is an internal error (3).
    import plumbscout.demo as demo

    real = demo.run_scan_workflow

    def accept_the_broken_page(path, cfg, *a, **k):
        # Only the broken page is let through; the earlier scans stay real.
        return {"snapshot_id": "x"} if "site-down" in str(path).lower() else real(path, cfg, *a, **k)

    monkeypatch.setattr(demo, "run_scan_workflow", accept_the_broken_page)
    assert demo.run_demo(tmp_path / "out") == 3


# Overnight pass 1 -------------------------------------------------------------------------

def test_rows_of_a_rejected_table_do_not_hide_the_same_rows_in_the_catalogue():
    # Table 1 parses PIPE-15 and then fails; its PIPE-15 must not make table 2's PIPE-15 a "duplicate".
    teaser = f"<table>{_rows(('PIPE-15', 'Pipe', '21.80'), ('Total', 'x', 'see below'))}</table>"
    catalogue = f"<table>{_rows(('PIPE-15', 'Pipe', '22.00'), ('TEE-22', 'Tee', '6.90'))}</table>"
    records, _ = _extract(teaser + catalogue)
    assert [(r["sku"], str(r["price"])) for r in records] == [("PIPE-15", "22.00"), ("TEE-22", "6.90")]
    records, ex = _extract(teaser + catalogue.replace("22.00", "21.80"))
    assert [r["sku"] for r in records] == ["PIPE-15", "TEE-22"]
    assert not any("duplicate" in w for w in ex.warnings)


def test_bounded_watch_whose_last_scan_failed_does_not_exit_0(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["watch", "missing.html", "--max-runs", "1", "--every", "10s"]) != 0


def test_guessed_encoding_warning_reaches_the_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "c.json").write_text(json.dumps({"schema": SCHEMA, "required_fields": ["sku", "price"]}))
    (tmp_path / "a.html").write_bytes(f"<table>{_rows(('A', 'Café', '1.00'))}</table>".encode("cp1252"))
    assert cli.main(["scan", "a.html", "--config", "c.json"]) == 0
    assert "Windows-1252" in capsys.readouterr().err
    assert cli.main(["diff", "a.html", "a.html", "--config", "c.json"]) == 0
    assert "Windows-1252" in capsys.readouterr().err


def test_cache_file_stores_the_redacted_url(tmp_path, monkeypatch):
    cfg = PlumbScoutConfig.from_dict({"allowlist": ["a.example"], "cache_dir": str(tmp_path / "c"),
                                      "pacing_delay": 0})
    r = Retriever(cfg.retrieval)
    monkeypatch.setattr(r, "_check_host", lambda parsed: None)

    class Resp:
        headers = type("H", (), {"get_content_charset": staticmethod(lambda: "utf-8")})()
        _chunks = [b"<table></table>", b""]

        def read1(self, n):
            return self._chunks.pop(0)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(r._opener, "open", lambda req, timeout: Resp())
    r.fetch("https://user:secret@a.example/list?token=abc", refresh=True)
    stored = "".join(f.read_text(encoding="utf-8") for f in (tmp_path / "c").iterdir())
    assert "secret" not in stored and "token" not in stored and "https://a.example/list" in stored
