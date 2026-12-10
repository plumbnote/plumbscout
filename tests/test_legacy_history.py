"""History left behind by versions before 1.2.0: detect it, warn, and copy it only when asked."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from plumbscout import cli
from plumbscout.snapshot import (
    LATEST_POINTER,
    SnapshotConfig,
    SnapshotHistory,
    copy_history,
    find_legacy_history,
    has_snapshots,
)

PAGE = "<table><tr><td>A1</td><td>10.00</td></tr><tr><td>B2</td><td>5.00</td></tr></table>"


def _history(folder: Path, *prices: str) -> list:
    hist = SnapshotHistory(SnapshotConfig(history_dir=folder))
    return [hist.save_snapshot([{"unique_key": "A1", "data": {"sku": "A1", "price": p}}]) for p in prices]


@pytest.fixture
def upgraded(tmp_path, monkeypatch):
    """A config in cfg/ and the old ./.history in the working directory, as before 1.2.0."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    (tmp_path / "cfg").mkdir()
    config = tmp_path / "cfg" / "scout.json"
    config.write_text(json.dumps({"schema": {"sku": "str", "price": "decimal"}}))
    ids = _history(tmp_path / ".history", "10", "11")
    return config, ids


# Detection -------------------------------------------------------------------------------

def test_old_history_is_found_while_the_new_folder_is_missing(tmp_path):
    _history(tmp_path / "old", "10")
    assert find_legacy_history(tmp_path / "new", [tmp_path / "nothing", tmp_path / "old"]) == tmp_path / "old"


def test_no_warning_once_the_new_folder_has_snapshots(tmp_path):
    _history(tmp_path / "old", "10")
    _history(tmp_path / "new", "12")
    assert find_legacy_history(tmp_path / "new", [tmp_path / "old"]) is None


def test_the_new_folder_itself_and_non_snapshot_json_do_not_count(tmp_path):
    _history(tmp_path / "same", "10")
    assert find_legacy_history(tmp_path / "same" / ".." / "same", [tmp_path / "same"]) is None
    (tmp_path / "junk").mkdir()
    (tmp_path / "junk" / "config.json").write_text("{}")
    assert find_legacy_history(tmp_path / "new", [tmp_path / "junk"]) is None


def test_cli_warning_names_both_folders_and_the_command(upgraded, capsys):
    config, _ = upgraded
    assert cli.main(["scan", "page.html", "--config", str(config)]) == 2  # page.html is missing
    err = capsys.readouterr().err
    assert str(config.parent / ".history") in err
    assert str(Path(".history").resolve()) in err
    assert "plumbscout import-history --config" in err


def test_cli_warns_about_an_old_home_history_too(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    _history(tmp_path / "home" / ".history", "10")
    config = tmp_path / "cfg" / "scout.json"
    config.parent.mkdir()
    config.write_text("{}")
    (tmp_path / "page.html").write_text(PAGE)
    assert cli.main(["scan", "page.html", "--config", str(config)]) == 0
    assert str(tmp_path / "home" / ".history") in capsys.readouterr().err


def test_cli_does_not_warn_when_the_new_history_exists(upgraded, capsys):
    config, _ = upgraded
    _history(config.parent / ".history", "12")
    (Path("page.html")).write_text(PAGE)
    assert cli.main(["scan", "page.html", "--config", str(config)]) == 0
    assert "older version" not in capsys.readouterr().err


def test_an_absolute_history_dir_never_warns(upgraded, capsys):
    config, _ = upgraded
    config.write_text(json.dumps({"history_dir": str(config.parent / "abs")}))
    Path("page.html").write_text(PAGE)
    assert cli.main(["scan", "page.html", "--config", str(config)]) == 0
    assert "older version" not in capsys.readouterr().err


# Copy ------------------------------------------------------------------------------------

def test_copy_is_exact_and_leaves_the_old_folder_alone(tmp_path):
    ids = _history(tmp_path / "old", "10", "11")
    before = {f.name: f.read_bytes() for f in (tmp_path / "old").iterdir()}
    assert copy_history(tmp_path / "old", tmp_path / "new") == 2
    assert {f.name: f.read_bytes() for f in (tmp_path / "old").iterdir()} == before
    assert {f.name: f.read_bytes() for f in (tmp_path / "new").iterdir()} == before  # pointer included
    assert (tmp_path / "new" / LATEST_POINTER).read_text() == ids[-1]
    assert SnapshotHistory(SnapshotConfig(history_dir=tmp_path / "new")).latest_snapshot()["id"] == ids[-1]


def test_copy_refuses_when_the_destination_has_snapshots(tmp_path):
    _history(tmp_path / "old", "10")
    kept = _history(tmp_path / "new", "12")
    with pytest.raises(FileExistsError):
        copy_history(tmp_path / "old", tmp_path / "new")
    assert [f.stem for f in (tmp_path / "new").glob("*.json")] == kept


def test_copy_refuses_an_empty_source_and_the_same_folder(tmp_path):
    with pytest.raises(FileNotFoundError):
        copy_history(tmp_path / "missing", tmp_path / "new")
    _history(tmp_path / "old", "10")
    with pytest.raises(ValueError):
        copy_history(tmp_path / "old", tmp_path / "old")


def test_import_history_command_copies_and_the_next_scan_compares(upgraded, capsys):
    config, ids = upgraded
    assert cli.main(["import-history", "--config", str(config)]) == 0
    assert "Copied 2 snapshot(s)" in capsys.readouterr().out
    assert has_snapshots(Path(".history"))  # the old folder is still there
    assert sorted(f.stem for f in (config.parent / ".history").glob("*.json")) == sorted(ids)
    Path("page.html").write_text(PAGE)
    assert cli.main(["scan", "page.html", "--config", str(config)]) == 0
    out = capsys.readouterr()
    assert "older version" not in out.err and "No previous snapshot" not in out.out


def test_import_history_refuses_a_destination_with_snapshots(upgraded, capsys):
    config, _ = upgraded
    kept = _history(config.parent / ".history", "12")
    assert cli.main(["import-history", "--config", str(config), "--from", ".history"]) == 2
    assert "already has snapshots" in capsys.readouterr().err
    assert [f.stem for f in (config.parent / ".history").glob("*.json")] == kept


def test_import_history_without_an_old_folder_says_what_to_do(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    (tmp_path / "scout.json").write_text("{}")
    assert cli.main(["import-history", "--config", "scout.json"]) == 2
    assert "--from PATH" in capsys.readouterr().err


def test_import_history_needs_a_config(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["import-history"])
    assert exc.value.code == 2


# GUI ---------------------------------------------------------------------------------------

def test_gui_shows_the_notice_and_copies_only_on_click(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from plumbscout.config import PlumbScoutConfig
    from plumbscout.gui import create_application
    from plumbscout.ui.history_panel import HistoryPanelWidget

    create_application(["plumbscout-test"])
    _history(tmp_path / "home" / ".history", "10")
    panel = HistoryPanelWidget()
    panel.legacy_candidates = [tmp_path / "home" / ".history"]
    panel.set_config(PlumbScoutConfig.from_dict({"history_dir": str(tmp_path / "appdata" / "history")}))
    panel.refresh_history()
    assert not panel.legacy_notice.isHidden()
    assert str(tmp_path / "home" / ".history") in panel.legacy_label.text()
    assert not (tmp_path / "appdata").exists()  # nothing copied until the user asks

    assert panel.copy_legacy_history() == 1
    assert panel.snapshots_table.rowCount() == 1
    assert panel.legacy_notice.isHidden()
    assert has_snapshots(tmp_path / "home" / ".history")


def test_gui_looks_for_old_history_where_the_cli_does(tmp_path, monkeypatch):
    """A config with history_dir "hist" kept its history in ./hist before 1.2.0, not ./.history."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    from plumbscout.gui import create_application, create_main_window

    create_application(["plumbscout-test"])
    _history(tmp_path / "hist", "10")
    config = tmp_path / "cfg" / "scout.json"
    config.parent.mkdir()
    config.write_text(json.dumps({"history_dir": "hist"}))
    for load in ("load_config_file", "schema_mapper"):
        window = create_main_window()
        if load == "load_config_file":
            window.load_config_file(config)
        else:
            window.schema_mapper.load_config_from_file(str(config))
        assert window.history_panel.legacy_source == Path("hist"), load
        window.close()
