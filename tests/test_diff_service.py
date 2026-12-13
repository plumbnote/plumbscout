"""Tests for the headless desktop diff service and tolerant snapshot listing."""

import csv
import io
import json
import tempfile
from decimal import Decimal
from pathlib import Path

import pytest

from plumbscout.config import PlumbScoutConfig, SnapshotConfig
from plumbscout.diff_service import (
    compare_snapshots_by_id,
    compute_detailed_diff,
    config_to_dict,
    export_diff_csv,
    export_diff_json,
    extract_for_snapshot,
    preview_html_table,
    run_scan_workflow,
)
from plumbscout.snapshot import SnapshotHistory


def _records():
    previous = [
        {"unique_key": "B", "data": {"sku": "B", "price": "26.00", "name": "bolt"}},
        {"unique_key": "A", "data": {"sku": "A", "price": "10.00", "name": "anchor"}},
        {"unique_key": "C", "data": {"sku": "C", "price": "5.00", "name": "clip"}},
    ]
    current = [
        {"unique_key": "B", "data": {"sku": "B", "price": "24.00", "name": "bolt"}},
        {"unique_key": "A", "data": {"sku": "A", "price": "10.00", "name": "anchor"}},
        {"unique_key": "D", "data": {"sku": "D", "price": "1.00", "name": "dowel"}},
    ]
    return current, previous


def test_compute_detailed_diff_added_changed_removed_and_price_delta():
    current, previous = _records()
    result = compute_detailed_diff(current, previous, price_fields=["price"])

    assert result["added"] == ["D"]
    assert result["changed"] == ["B"]
    assert result["removed"] == ["C"]
    assert result["counts"] == {
        "added": 1,
        "changed": 1,
        "removed": 1,
        "unchanged": 1,
        "total": 3,
    }
    assert [row["status"] for row in result["rows"]] == ["changed", "added", "removed"]
    assert [row["unique_key"] for row in result["rows"]] == ["B", "D", "C"]

    changed = result["rows"][0]
    assert changed["changed_fields"] == ["price"]
    assert changed["previous_data"]["price"] == "26.00"
    assert changed["current_data"]["price"] == "24.00"
    delta = changed["price_deltas"]["price"]
    assert delta["previous"] == "26.00"
    assert delta["current"] == "24.00"
    assert Decimal(delta["delta"]) == Decimal("-2.00")
    assert delta["percent"] == round(
        float((Decimal("24.00") - Decimal("26.00")) / Decimal("26.00") * 100),
        2,
    )

    added = result["rows"][1]
    assert added["previous_data"] == {}
    assert added["price_deltas"] == {}
    removed = result["rows"][2]
    assert removed["current_data"] == {}
    assert removed["price_deltas"] == {}


def test_compute_detailed_diff_zero_previous_price_and_decimal_equality():
    current = [
        {"unique_key": "Z", "data": {"price": "5.00"}},
        {"unique_key": "EQ", "data": {"price": Decimal("10.0")}},
    ]
    previous = [
        {"unique_key": "Z", "data": {"price": "0.00"}},
        {"unique_key": "EQ", "data": {"price": Decimal("10.00")}},
    ]
    result = compute_detailed_diff(current, previous, price_fields={"price"})
    assert result["changed"] == ["Z"]
    assert result["counts"]["unchanged"] == 1
    zero = result["rows"][0]["price_deltas"]["price"]
    assert zero["percent"] is None
    assert Decimal(zero["delta"]) == Decimal("5.00")


def test_compute_detailed_diff_status_priority_then_key():
    current = [
        {"unique_key": "M", "data": {"price": "2"}},
        {"unique_key": "A", "data": {"price": "9"}},
    ]
    previous = [
        {"unique_key": "Z", "data": {"price": "1"}},
        {"unique_key": "A", "data": {"price": "3"}},
        {"unique_key": "B", "data": {"price": "4"}},
    ]
    result = compute_detailed_diff(current, previous, price_fields=["price"])
    assert [(row["status"], row["unique_key"]) for row in result["rows"]] == [
        ("changed", "A"),
        ("added", "M"),
        ("removed", "B"),
        ("removed", "Z"),
    ]


def test_export_diff_json_and_csv():
    current, previous = _records()
    result = compute_detailed_diff(current, previous, price_fields=["price"])
    encoded = export_diff_json(result)
    assert encoded == json.dumps(result, indent=2)
    assert json.loads(encoded)["changed"] == ["B"]

    table = list(csv.DictReader(io.StringIO(export_diff_csv(result))))
    assert list(table[0].keys()) == [
        "status",
        "unique_key",
        "changed_fields",
        "previous_json",
        "current_json",
        "price_delta",
        "price_percent",
    ]
    assert table[0]["status"] == "changed"
    assert table[0]["unique_key"] == "B"
    assert table[0]["changed_fields"] == "price"
    assert json.loads(table[0]["previous_json"])["price"] == "26.00"
    assert table[0]["price_delta"] == result["rows"][0]["price_deltas"]["price"]["delta"]
    assert table[0]["price_percent"] == str(result["rows"][0]["price_deltas"]["price"]["percent"])
    assert table[1]["price_delta"] == ""
    assert table[1]["price_percent"] == ""


def test_export_diff_csv_multiple_price_fields_and_zero_percent():
    result = compute_detailed_diff(
        [{"unique_key": "P", "data": {"price": "0", "cost": "3"}}],
        [{"unique_key": "P", "data": {"price": "0", "cost": "1"}}],
        price_fields=["price", "cost"],
    )
    # price is unchanged (0 -> 0); only cost is a delta. A second changed price
    # field is covered by forcing both values to differ below.
    both = compute_detailed_diff(
        [{"unique_key": "P", "data": {"price": "2", "cost": "4"}}],
        [{"unique_key": "P", "data": {"price": "0", "cost": "2"}}],
        price_fields=["cost", "price"],
    )
    row = both["rows"][0]
    assert row["changed_fields"] == ["cost", "price"]
    assert row["price_deltas"]["price"]["percent"] is None
    assert Decimal(row["price_deltas"]["cost"]["delta"]) == Decimal("2")
    parsed = list(csv.DictReader(io.StringIO(export_diff_csv(both))))[0]
    assert json.loads(parsed["price_delta"]) == {
        "cost": row["price_deltas"]["cost"]["delta"],
        "price": row["price_deltas"]["price"]["delta"],
    }
    percents = json.loads(parsed["price_percent"])
    assert percents["price"] is None
    assert percents["cost"] == row["price_deltas"]["cost"]["percent"]
    assert result["rows"][0]["price_deltas"]["cost"]["percent"] == 200.0


def test_preview_html_table():
    html = "<table><tr><td>a</td><td>b</td></tr><tr><td>c</td></tr></table>"
    preview = preview_html_table(html)
    assert preview["rows"] == [["a", "b"], ["c"]]
    assert preview["row_count"] == 2
    assert preview["col_count"] == 2
    empty = preview_html_table("<div>none</div>")
    assert empty == {"rows": [], "row_count": 0, "col_count": 0}


def _scan_config(history_dir: Path) -> PlumbScoutConfig:
    return PlumbScoutConfig.from_dict({
        "schema": {"sku": "str", "price": "decimal"},
        "required_fields": ["sku", "price"],
        "price_fields": ["price"],
        "unique_key_fields": ["sku"],
        "history_dir": str(history_dir),
        "cache_dir": None,
        "allowlist": [],
    })


def test_extract_and_local_scan_workflow_dry_run_then_save():
    html_v1 = "<table><tr><td>P-14</td><td>24.00</td></tr><tr><td>P-20</td><td>32.50</td></tr></table>"
    html_v2 = "<table><tr><td>P-14</td><td>20.00</td></tr><tr><td>P-20</td><td>32.50</td></tr></table>"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "catalogue.html"
        source.write_text(html_v1, encoding="utf-8")
        config = _scan_config(root / "history")

        extracted = extract_for_snapshot(html_v1, config)
        assert [row["unique_key"] for row in extracted] == ["P-14", "P-20"]
        assert "_unique_key" not in extracted[0]["data"]
        assert Decimal(extracted[0]["data"]["price"]) == Decimal("24.00")

        dry = run_scan_workflow(str(source), config, save=False)
        assert dry["saved"] is False
        assert dry["snapshot_id"] is None
        assert dry["previous_snapshot_id"] is None
        assert dry["diff"]["counts"]["added"] == 2
        assert dry["diff"]["counts"]["total"] == 2
        assert list((root / "history").glob("*.json")) == []

        saved = run_scan_workflow(str(source), config, save=True)
        assert saved["saved"] is True
        assert saved["snapshot_id"]
        assert saved["previous_snapshot_id"] is None

        source.write_text(html_v2, encoding="utf-8")
        second = run_scan_workflow(str(source), config, save=True)
        assert second["previous_snapshot_id"] == saved["snapshot_id"]
        assert second["diff"]["changed"] == ["P-14"]
        assert second["diff"]["counts"]["unchanged"] == 1
        assert second["diff"]["rows"][0]["unique_key"] == "P-14"
        assert "price" in second["diff"]["rows"][0]["price_deltas"]

        missing = root / "missing.html"
        with pytest.raises(FileNotFoundError):
            run_scan_workflow(str(missing), config, save=False)


def test_compare_snapshots_by_id():
    with tempfile.TemporaryDirectory() as tmp:
        history = SnapshotHistory(SnapshotConfig(history_dir=Path(tmp)))
        previous_id = history.save_snapshot([
            {"unique_key": "P-14", "data": {"sku": "P-14", "price": "26.00"}},
        ])
        current_id = history.save_snapshot([
            {"unique_key": "P-14", "data": {"sku": "P-14", "price": "24.00"}},
            {"unique_key": "P-30", "data": {"sku": "P-30", "price": "1.00"}},
        ])
        diff = compare_snapshots_by_id(history, current_id, previous_id, price_fields=["price"])
        assert diff["changed"] == ["P-14"]
        assert diff["added"] == ["P-30"]
        assert diff["rows"][0]["price_deltas"]["price"]["percent"] == round(
            float((Decimal("24.00") - Decimal("26.00")) / Decimal("26.00") * 100),
            2,
        )
        with pytest.raises(ValueError):
            compare_snapshots_by_id(history, "missing", previous_id)


def test_config_to_dict_round_trip():
    with tempfile.TemporaryDirectory() as tmp:
        raw = {
            "schema": {"sku": "str", "name": "str", "price": "decimal"},
            "required_fields": ["price", "sku"],
            "price_fields": ["price"],
            "unique_key_fields": ["sku"],
            "column_indexes": {"sku": 0, "price": 2},
            "allowlist": ["example.com", "shop.example"],
            "max_redirects": 3,
            "pacing_delay": 0.5,
            "cache_dir": str(Path(tmp) / "cache"),
            "history_dir": str(Path(tmp) / "history"),
            "export_formats": ["csv", "json"],
            "deterministic_reporting": False,
        }
        config = PlumbScoutConfig.from_dict(raw)
        flat = config_to_dict(config)
        json.dumps(flat)
        again = PlumbScoutConfig.from_dict(flat)
        assert again.extraction.schema == config.extraction.schema
        assert again.extraction.required_fields == config.extraction.required_fields
        assert again.extraction.price_fields == config.extraction.price_fields
        assert again.extraction.unique_key_fields == config.extraction.unique_key_fields
        assert again.extraction.column_indexes == config.extraction.column_indexes
        assert again.retrieval.allowlist == config.retrieval.allowlist
        assert again.retrieval.max_redirects == config.retrieval.max_redirects
        assert again.retrieval.pacing_delay == config.retrieval.pacing_delay
        assert again.retrieval.cache_dir == config.retrieval.cache_dir
        assert again.snapshot.history_dir == config.snapshot.history_dir
        # Keys the engine does not read are carried through untouched, not dropped.
        assert again.extras == {"export_formats": ["csv", "json"], "deterministic_reporting": False}


def test_snapshot_listing_skips_invalid_files_and_sorts_newest_first():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        history = SnapshotHistory(SnapshotConfig(history_dir=root))
        older_id = history.save_snapshot([
            {"unique_key": "OLD", "data": {"sku": "OLD"}},
        ])
        newer_id = history.save_snapshot([
            {"unique_key": "NEW", "data": {"sku": "NEW"}},
        ])
        older_path = root / f"{older_id}.json"
        newer_path = root / f"{newer_id}.json"
        older = json.loads(older_path.read_text(encoding="utf-8"))
        newer = json.loads(newer_path.read_text(encoding="utf-8"))
        older["created_at"] = "2026-01-01T00:00:00"
        newer["created_at"] = "2026-06-01T00:00:00"
        older_path.write_text(json.dumps(older), encoding="utf-8")
        newer_path.write_text(json.dumps(newer), encoding="utf-8")
        (root / "notes.json").write_text(json.dumps({"hello": "world"}), encoding="utf-8")
        (root / "broken.json").write_text("{not json", encoding="utf-8")

        listed = history.list_snapshots()
        assert [item["id"] for item in listed] == [newer_id, older_id]
        exported = json.loads(history.export_json())
        assert [snap["id"] for snap in exported] == [older_id, newer_id]
        assert {row["unique_key"] for snap in exported for row in snap["records"]} == {"OLD", "NEW"}
        csv_text = history.export_csv()
        assert "OLD" in csv_text and "NEW" in csv_text
        assert "hello" not in csv_text
