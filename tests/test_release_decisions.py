"""Release 1.2.0 decisions: POA rows, no automatic pruning, .csv in the CLI, demo vs old history."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from plumbscout import cli
from plumbscout.config import PlumbScoutConfig
from plumbscout.diff_service import extract_for_snapshot, run_scan_workflow
from plumbscout.extraction import ValidationError
from plumbscout.snapshot import SnapshotHistory

CONFIG = {"schema": {"sku": "str", "name": "str", "price": "decimal"}, "required_fields": ["sku", "price"],
          "price_fields": ["price"], "unique_key_fields": ["sku"]}


def _table(*rows) -> str:
    return "<table>" + "".join(f"<tr><td>{s}</td><td>{n}</td><td>{p}</td></tr>" for s, n, p in rows) + "</table>"


def _write_config(tmp_path: Path, **extra) -> Path:
    path = tmp_path / "scout.json"
    path.write_text(json.dumps({**CONFIG, "history_dir": "history", **extra}), encoding="utf-8")
    return path


def test_one_poa_row_is_skipped_with_a_warning_not_the_whole_table(tmp_path):
    page = tmp_path / "p.html"
    page.write_text(_table(("A1", "Pipe", "1.00"), ("B2", "Valve", "POA"), ("C3", "Elbow", "3.00")))
    result = run_scan_workflow(str(page), PlumbScoutConfig.from_dict({**CONFIG, "history_dir": str(tmp_path / "h")}))
    assert [r["unique_key"] for r in result["records"]] == ["A1", "C3"]
    assert any("Row 2" in w and "POA" in w and "skipped" in w for w in result["warnings"])


def test_mostly_unreadable_rows_still_fail_closed():
    cfg = PlumbScoutConfig.from_dict(CONFIG)
    with pytest.raises(ValidationError, match="POA"):
        extract_for_snapshot(_table(("A1", "Pipe", "1.00"), ("B2", "Valve", "POA"), ("C3", "Elbow", "POA")), cfg)


def test_history_is_never_pruned_by_default_and_keep_prunes(tmp_path, capsys):
    assert PlumbScoutConfig.from_dict({}).snapshot.keep_snapshots == 0  # 0 keeps every snapshot
    config = _write_config(tmp_path)
    page = tmp_path / "p.html"
    for price in ("1.00", "2.00", "3.00", "4.00"):
        page.write_text(_table(("A1", "Pipe", price)))
        assert cli.main(["scan", str(page), "--config", str(config)]) == 0
    history = SnapshotHistory(PlumbScoutConfig.from_dict({"history_dir": str(tmp_path / "history")}).snapshot)
    assert len(history.list_snapshots()) == 4

    page.write_text(_table(("A1", "Pipe", "5.00")))
    assert cli.main(["scan", str(page), "--config", str(config), "--keep", "2"]) == 0
    assert len(history.list_snapshots()) == 2
    assert cli.main(["scan", str(page), "--config", str(config), "--keep", "-1"]) == 2


def test_scan_and_diff_accept_csv(tmp_path, capsys):
    config = _write_config(tmp_path)
    old, new = tmp_path / "old.csv", tmp_path / "new.csv"
    old.write_text("sku,name,price\nA1,Pipe,10.00\nB2,Valve,5.00\n", encoding="utf-8")
    new.write_text("﻿sku,name,price\nA1,Pipe,12.00\nB2,Valve,5.00\n", encoding="utf-8")
    assert cli.main(["diff", str(old), str(new), "--config", str(config)]) == 0
    assert "A1" in capsys.readouterr().out
    assert cli.main(["scan", str(old), "--config", str(config)]) == 0
    assert cli.main(["scan", str(new), "--config", str(config), "--max-rise", "5"]) == 0  # alert, no flag
    assert cli.main(["scan", str(old), "--config", str(config), "--max-drop", "5", "--fail-on-alert"]) == 1


def test_loading_the_demo_never_offers_old_history(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path / "tmp"))
    from plumbscout.gui import create_application, create_main_window

    create_application(["plumbscout-test"])
    old = SnapshotHistory(PlumbScoutConfig.from_dict({"history_dir": str(tmp_path / ".history")}).snapshot)
    old.save_snapshot([{"unique_key": "A1", "data": {"sku": "A1", "price": "1"}}])
    window = create_main_window()
    window.load_demo_example()
    assert window.history_panel.legacy_source is None
    assert window.history_panel.legacy_notice.isHidden()
    window.close()
