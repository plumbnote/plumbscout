"""Bugs found by the Pass 4 review. Each test failed before its fix."""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from plumbscout import cli
from plumbscout.alerts import AlertRules
from plumbscout.diff_service import compute_detailed_diff
from plumbscout.extraction import parse_price
from plumbscout.retrieval import Retriever
from plumbscout.scheduler import build_status_payload, build_webhook_payload, scan_once
from plumbscout.alerts import AlertViolation

from test_mvp_hardening import GOOD, _cfg, _local_cfg, _page, _Server, _send


@pytest.mark.parametrize("text, amount", [
    ("1.234,-", Decimal("1234")),
    ("CHF 1.234.-", Decimal("1234")),
    ("1'234.-", Decimal("1234")),
    ("12,-", Decimal("12")),
])
def test_whole_unit_price_with_thousands_grouping_is_not_divided_by_1000(text, amount):
    assert parse_price(text)[0] == amount


def test_discord_content_is_not_html_escaped_but_slack_text_is():
    alert = AlertViolation("warning", "max_price_increase_pct", "Nuts & Bolts rose (threshold: >= +10.0%)")
    payload = build_webhook_payload("src", {"counts": {"changed": 1}}, [alert])
    assert "Nuts & Bolts" in payload["content"] and ">= +10.0%" in payload["content"]
    assert "Nuts &amp; Bolts" in payload["text"]
    status = build_status_payload("src", "failed", "x > y")
    assert "x > y" in status["content"] and "x &gt; y" in status["text"]


def test_keys_stored_with_line_breaks_by_older_versions_still_match():
    previous = [{"unique_key": "Widget\n    B", "data": {"name": "Widget\n    B", "price": "5.00"}}]
    current = [{"unique_key": "Widget B", "data": {"name": "Widget B", "price": "5.00"}}]
    diff = compute_detailed_diff(current, previous, price_fields=["price"])
    assert diff["added"] == [] and diff["removed"] == []


def test_watch_change_is_reported_again_when_the_webhook_failed(tmp_path):
    cfg = _cfg(tmp_path)
    page = Path(_page(tmp_path, "live.html", GOOD))
    scan_once(str(page), cfg, AlertRules())  # baseline
    page.write_text(GOOD.replace("10.00", "12.00"), encoding="utf-8")

    with _Server(lambda h: _send(h, b"down", status=500)) as broken:
        failed = scan_once(str(page), cfg, AlertRules(), webhook_url=broken.url, notify_on="changes")
    assert failed.notified is False and "webhook failed" in failed.error

    with _Server(lambda h: _send(h, b"ok")) as hook:
        retry = scan_once(str(page), cfg, AlertRules(), webhook_url=hook.url, notify_on="changes")
    assert retry.diff["counts"]["changed"] == 1, "the unsent change must be reported again"
    assert retry.notified is True and retry.snapshot_id


def test_url_without_charset_header_is_decoded_like_a_saved_file(tmp_path):
    body = '<meta charset="iso-8859-1"><table><tr><td>Grün</td><td>1.00</td></tr></table>'.encode("latin-1")
    with _Server(lambda h: _send(h, body, content_type="text/html")) as server:
        text = Retriever(_local_cfg(tmp_path).retrieval).fetch(server.url, refresh=True)
    assert "Grün" in text


def test_diff_does_not_warn_that_it_starts_a_new_baseline(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    from plumbscout.snapshot import SnapshotConfig, SnapshotHistory

    SnapshotHistory(SnapshotConfig(history_dir=tmp_path / ".history")).save_snapshot(
        [{"unique_key": "A1", "data": {"sku": "A1", "price": "10"}}])
    config = tmp_path / "cfg" / "scout.json"
    config.parent.mkdir()
    config.write_text(json.dumps({"schema": {"sku": "str", "price": "decimal"}}))
    old, new = _page(tmp_path, "old.html", GOOD), _page(tmp_path, "new.html", GOOD)
    assert cli.main(["diff", old, new, "--config", str(config)]) == 0
    assert "new baseline" not in capsys.readouterr().err
