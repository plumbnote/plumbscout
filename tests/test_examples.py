"""Every command the examples' READMEs give runs and says what the README says."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _copy(name: str, tmp_path: Path) -> Path:
    shutil.copytree(EXAMPLES / name, tmp_path / name, ignore=shutil.ignore_patterns("out", "history"))
    return tmp_path / name


def _run(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PLUMBSCOUT_NO_UPDATE_CHECK": "1"}
    return subprocess.run([sys.executable, "-m", "plumbscout", *args], cwd=cwd, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=120)


def test_diff_two_price_lists(tmp_path):
    here = _copy("diff-two-price-lists", tmp_path)
    done = _run(here, "diff", "old.csv", "new.csv", "--config", "scout.json", "--report", "out/changes.html")
    assert done.returncode == 0, done.stderr
    assert "3 changed, 1 added, 1 removed, 2 unchanged" in done.stdout
    assert "VALVE-15.price increased by +13.42%" in done.stderr
    assert "<html" in (here / "out" / "changes.html").read_text(encoding="utf-8")


def test_scan_and_history(tmp_path):
    here = _copy("scan-and-history", tmp_path)
    first = _run(here, "scan", "week1.html", "--config", "scout.json")
    assert first.returncode == 0 and "first snapshot" in first.stdout, first.stderr
    second = _run(here, "scan", "week2.html", "--config", "scout.json", "--report", "out/changes.md")
    assert second.returncode == 0, second.stderr
    assert "CU-15  price 21.80 -> 24.90 (+3.10, +14.22%)" in second.stdout
    assert "CU-15.price increased by +14.22%" in second.stderr
    history = json.loads(_run(here, "history", "--config", "scout.json").stdout)
    assert len(history) == 2 and (here / "history").is_dir()
    assert "No changes since snapshot" in _run(here, "scan", "week2.html", "--config", "scout.json").stdout


def test_junit_for_ci(tmp_path):
    here = _copy("junit-for-ci", tmp_path)
    flags = ["--max-rise", "10", "--report", "out/junit.xml", "--report", "out/report.md", "--fail-on-alert"]
    assert _run(here, "diff", "before.csv", "after-small-rise.csv", *flags).returncode == 0
    done = _run(here, "diff", "before.csv", "after-big-change.csv", *flags)
    assert done.returncode == 1, done.stderr
    junit = (here / "out" / "junit.xml").read_text(encoding="utf-8")
    assert 'name="max_removed_count"' in junit and 'name="max_price_increase_pct"' in junit


def test_currencies(tmp_path):
    here = _copy("currencies", tmp_path)
    done = _run(here, "diff", "januar.html", "februar.html", "--config", "scout.json")
    assert done.returncode == 0, done.stderr
    assert "price_currency EUR -> USD" in done.stdout
    assert "WP-01  price 7490.00 -> 7890.00 (+400.00, +5.34%)" in done.stdout


def test_mcp_client(tmp_path):
    for name in ("mcp-client", "diff-two-price-lists"):
        _copy(name, tmp_path)
    done = subprocess.run([sys.executable, "client.py"], cwd=tmp_path / "mcp-client", capture_output=True,
                          text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr
    assert "compare_price_lists counts: {'added': 1, 'changed': 3, 'removed': 1" in done.stdout
    assert "get_reference" in done.stdout


@pytest.mark.parametrize("workflow", ["price-watch.yml", "pr-check.yml"])
def test_github_action_examples_use_the_action(workflow):
    text = (EXAMPLES / "github-action" / workflow).read_text(encoding="utf-8")
    assert "uses: plumbnote/plumbscout@" in text


def test_every_example_folder_has_a_readme_listed_in_the_index():
    index = (EXAMPLES / "README.md").read_text(encoding="utf-8")
    for folder in (p for p in EXAMPLES.iterdir() if p.is_dir()):
        assert (folder / "README.md").is_file(), folder.name
        assert f"]({folder.name}/)" in index, folder.name
