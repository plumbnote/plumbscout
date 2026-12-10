"""Pass 2 polish: --help shows working examples; common errors say what to do next."""

from __future__ import annotations

import json

import pytest

from plumbscout import cli
from plumbscout.retrieval import RetrievalPolicyError, Retriever
from plumbscout.config import RetrievalConfig


def test_help_ends_with_examples_and_exit_codes(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "examples:" in out and "plumbscout demo" in out and "130 interrupted" in out


def test_help_example_template_exists(capsys):
    # The example must work as printed.
    assert cli.main(["templates", "named_catalogue"]) == 0
    assert json.loads(capsys.readouterr().out)["schema"]


def test_empty_allowlist_error_says_which_domain_to_add(tmp_path):
    r = Retriever(RetrievalConfig(allowlist=set(), cache_dir=tmp_path))
    with pytest.raises(RetrievalPolicyError, match=r'"allowlist": \["supplier.example"\]'):
        r.fetch("https://supplier.example/prices")


def test_offline_miss_says_to_run_once_online(tmp_path):
    r = Retriever(RetrievalConfig(allowlist={"supplier.example"}, cache_dir=tmp_path))
    with pytest.raises(RetrievalPolicyError, match="without --offline"):
        r.fetch("https://supplier.example/prices", offline=True)


def test_cli_empty_allowlist_is_one_line_and_exit_2(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "scout.json").write_text("{}")
    assert cli.main(["scan", "https://supplier.example/prices", "--config", "scout.json"]) == 2
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1 and "Add it to" in err[0]


def test_help_examples_that_read_a_page_pass_a_config(capsys):
    # Without --config the 2-column default layout is used, which the example pages do not match.
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    examples = capsys.readouterr().out.split("examples:")[1]
    for line in examples.splitlines():
        if line.strip().startswith(("plumbscout scan", "plumbscout diff", "plumbscout watch")):
            assert "--config" in line, line


def test_errors_use_the_suite_prefix(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["cache"]) == 2
    assert cli.main(["scan", "missing.html"]) == 2
    lines = capsys.readouterr().err.strip().splitlines()
    assert lines and all(line.startswith("plumbscout: error: ") for line in lines), lines
    assert not any("Error: " in line for line in lines)


def test_help_usage_is_one_short_line(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    assert capsys.readouterr().out.splitlines()[0] == "usage: plumbscout [-h] [--version] [--debug] <command> ..."


def test_cache_clear_without_cache_dir_says_how_to_fix_it(tmp_path, capsys):
    config = tmp_path / "scout.json"
    config.write_text("{}")
    assert cli.main(["cache", "--clear", "--config", str(config)]) == 2
    assert 'add "cache_dir": ".cache"' in capsys.readouterr().err
