"""The suite exit-code convention: 0 ok, 1 alert, 2 usage/config/input, 3 runtime, 130 Ctrl+C."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from plumbscout import cli
from plumbscout.retrieval import RetrievalError, Retriever

SCHEMA = {"sku": "str", "name": "str", "price": "decimal"}


def _page(path: Path, *rows) -> str:
    path.write_text("<table>" + "".join(
        f"<tr><td>{s}</td><td>{n}</td><td>{p}</td></tr>" for s, n, p in rows) + "</table>", encoding="utf-8")
    return str(path)


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PLUMB_DEBUG", raising=False)
    (tmp_path / "c.json").write_text(json.dumps({
        "schema": SCHEMA, "required_fields": ["sku", "price"], "allowlist": ["supplier.example"],
        "alerts": {"max_price_increase_pct": 5},
    }))
    return tmp_path


def test_0_success(workdir):
    page = _page(workdir / "a.html", ("A", "a", "1.00"))
    assert cli.main(["scan", page, "--config", "c.json", "--fail-on-alert"]) == 0


def test_1_alert_fired_with_fail_on_alert(workdir):
    page = workdir / "a.html"
    _page(page, ("A", "a", "1.00"))
    cli.main(["scan", str(page), "--config", "c.json"])
    _page(page, ("A", "a", "2.00"))
    assert cli.main(["scan", str(page), "--config", "c.json", "--fail-on-alert"]) == 1


@pytest.mark.parametrize("argv", [
    ["scan", "missing.html", "--config", "c.json"],              # missing input file
    ["scan", "a.html", "--config", "nope.json"],                 # missing config file
    ["scan", "a.html", "--config", "bad.json"],                  # invalid config
    ["scan", "https://other.example/p", "--config", "c.json"],   # refused by the allowlist
    ["scan", "empty.html", "--config", "c.json"],                # page without a catalogue
    ["cache"],                                                   # nothing to do
    ["watch", "missing.html", "--max-runs", "1", "--every", "10s"],
])
def test_2_usage_config_or_input_error(workdir, capsys, argv):
    _page(workdir / "a.html", ("A", "a", "1.00"))
    (workdir / "bad.json").write_text('{"pacing_delay": -1}')
    (workdir / "empty.html").write_text("<p>no table</p>")
    assert cli.main(argv) == 2
    err = capsys.readouterr().err
    assert "Traceback" not in err and err.strip()


def test_2_bad_flag_from_argparse(workdir):
    with pytest.raises(SystemExit) as exc:
        cli.main(["scan", "--no-such-flag"])
    assert exc.value.code == 2


def _network_down(*args, **kwargs):
    raise RetrievalError("Failed to fetch https://supplier.example/p: connection refused")


def test_3_network_error(workdir, monkeypatch):
    monkeypatch.setattr(Retriever, "fetch", _network_down)
    assert cli.main(["scan", "https://supplier.example/p", "--config", "c.json"]) == 3
    assert cli.main(["watch", "https://supplier.example/p", "--config", "c.json",
                     "--max-runs", "1", "--every", "10s"]) == 3


def test_3_unwritable_report(workdir, monkeypatch):
    page = _page(workdir / "a.html", ("A", "a", "1.00"))

    def denied(*a, **k):
        raise PermissionError("report.md is locked")

    monkeypatch.setattr(cli, "write_report", denied)
    assert cli.main(["scan", page, "--config", "c.json", "--report", "report.md"]) == 3


def test_3_unexpected_error_is_one_line_unless_debug(workdir, monkeypatch, capsys):
    def boom(args):
        raise RuntimeError("internal bug")

    monkeypatch.setattr(cli, "_cmd_templates", boom)
    assert cli.main(["templates"]) == 3
    err = capsys.readouterr().err
    assert "Traceback" not in err and "internal bug" in err and len(err.strip().splitlines()) == 1
    assert cli.main(["--debug", "templates"]) == 3
    assert "Traceback" in capsys.readouterr().err
    monkeypatch.setenv("PLUMB_DEBUG", "1")
    assert cli.main(["templates"]) == 3
    assert "Traceback" in capsys.readouterr().err


@pytest.mark.parametrize("value, shown", [("yes", True), ("true", True), ("0", False), ("", False)])
def test_plumb_debug_is_on_for_any_value_but_empty_or_0(workdir, monkeypatch, capsys, value, shown):
    monkeypatch.setattr(cli, "_cmd_templates", lambda args: 1 / 0)
    monkeypatch.setenv("PLUMB_DEBUG", value)
    assert cli.main(["templates"]) == 3
    assert ("Traceback" in capsys.readouterr().err) is shown


def test_130_interrupted(workdir, monkeypatch):
    def interrupted(args):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_cmd_templates", interrupted)
    assert cli.main(["templates"]) == 130


def test_130_watch_stopped_with_ctrl_c(workdir, monkeypatch):
    page = _page(workdir / "a.html", ("A", "a", "1.00"))
    import plumbscout.scheduler as scheduler

    real = scheduler.run_watch

    def ctrl_c(*a, **k):
        raise KeyboardInterrupt

    # The first scan runs for real; Ctrl+C arrives while waiting for the next one.
    monkeypatch.setattr(scheduler, "run_watch", lambda *a, **k: real(*a, sleep=ctrl_c, **k))
    assert cli.main(["watch", page, "--config", "c.json", "--every", "10s"]) == 130


def test_network_error_message_is_not_prefixed_twice(workdir, monkeypatch, capsys):
    monkeypatch.setattr(Retriever, "fetch", _network_down)
    assert cli.main(["scan", "https://supplier.example/p", "--config", "c.json"]) == 3
    assert capsys.readouterr().err.count("Failed to fetch") == 1
