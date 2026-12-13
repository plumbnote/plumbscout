"""Update check, guide, JUnit/multi-format reports, MCP resources and prompts, and the in-app guide."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from plumbscout import mcp, updater
from plumbscout.alerts import AlertViolation
from plumbscout.cli import main
from plumbscout.diff_service import compute_detailed_diff, export_diff_junit
from plumbscout.guide import TOURS

REPO = Path(__file__).resolve().parents[1]


# --- update check --------------------------------------------------------------------------

@pytest.mark.parametrize("value, off", [("", False), ("0", False), ("false", False), ("1", True), ("yes", True)])
def test_update_check_env_switch(value, off):
    assert updater.disabled_by_env({updater.ENV_DISABLE: value}) is off


def test_update_check_compares_versions():
    newer = updater.check(lambda: ("9.0.0", "https://github.com/plumbnote/plumbscout/releases/tag/v9.0.0"), "1.2.0")
    assert newer.update_available and "9.0.0 is available" in newer.message()
    same = updater.check(lambda: ("1.2.0", "u"), "1.2.0")
    assert not same.update_available and "up to date" in same.message()
    assert "no release" in updater.check(lambda: (None, None), "1.2.0").message()


def test_update_check_sends_only_the_request(monkeypatch):
    seen = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, limit):
            return json.dumps({"tag_name": "v2.0.0", "html_url": "https://github.com/x"}).encode()

    class Opener:
        def open(self, request, timeout):
            seen.update(url=request.full_url, headers=dict(request.header_items()), data=request.data)
            return Response()

    monkeypatch.setattr(updater.urllib.request, "build_opener", lambda *handlers: Opener())
    assert updater.fetch_latest() == ("2.0.0", "https://github.com/x")
    assert seen["url"] == "https://api.github.com/repos/plumbnote/plumbscout/releases/latest"
    assert seen["data"] is None
    assert {k.lower() for k in seen["headers"]} == {"accept", "user-agent"}


def test_update_check_refuses_redirects_off_github():
    handler = updater._SameHostRedirect()
    with pytest.raises(updater.UpdaterError):
        handler.redirect_request(None, None, 302, "", {}, "https://evil.example/x")


def test_update_check_offline_is_an_updater_error(monkeypatch):
    class Opener:
        def open(self, request, timeout):
            raise urllib.error.URLError("offline")

    monkeypatch.setattr(updater.urllib.request, "build_opener", lambda *handlers: Opener())
    with pytest.raises(updater.UpdaterError):
        updater.fetch_latest()


def test_check_update_command(monkeypatch, capsys):
    monkeypatch.setenv(updater.ENV_DISABLE, "1")
    assert main(["check-update"]) == 0 and "turned off" in capsys.readouterr().out
    monkeypatch.delenv(updater.ENV_DISABLE)
    monkeypatch.setattr(updater, "fetch_latest", lambda: ("1.0.0", "u"))
    assert main(["check-update"]) == 0 and "up to date" in capsys.readouterr().out

    def offline():
        raise updater.UpdaterError("could not reach GitHub")
    monkeypatch.setattr(updater, "fetch_latest", offline)
    assert main(["check-update"]) == 3


# --- guide ---------------------------------------------------------------------------------

def test_guide_command(capsys):
    assert main(["guide", "--list"]) == 0
    assert [line.split()[0] for line in capsys.readouterr().out.splitlines()] == [t.id for t in TOURS]
    assert main(["guide", "scanner"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("2. Scanner") and "$ plumbscout scan" in out
    assert main(["guide", "nope"]) == 2


def test_every_guide_command_exists(capsys):
    """Each command the guide shows is a real subcommand, and each flag it uses is one that subcommand has."""
    commands = [s.command for t in TOURS for s in t.steps if s.command]
    assert commands
    for command in commands:
        words = command.split(">")[0].split()[1:]
        with pytest.raises(SystemExit) as exit_:
            main([words[0], "--help"])
        assert exit_.value.code == 0, command
        help_text = capsys.readouterr().out
        for flag in (w for w in words if w.startswith("--")):
            assert flag in help_text, (command, flag)


# --- reports -------------------------------------------------------------------------------

def _diff():
    old = [{"unique_key": "A", "data": {"sku": "A", "price": "10.00"}},
           {"unique_key": "B", "data": {"sku": "B", "price": "5.00"}}]
    new = [{"unique_key": "A", "data": {"sku": "A", "price": "12.00"}},
           {"unique_key": "C<&>", "data": {"sku": "C<&>", "price": "1.00"}}]
    return compute_detailed_diff(new, old, ["price"])


def test_junit_report_lists_alerts_as_failures():
    alerts = [AlertViolation("critical", "max_removed_count", "1 item(s) removed: B\x01")]
    root = ET.fromstring(export_diff_junit(_diff(), alerts))
    suite = root.find("testsuite")
    assert suite.get("failures") == "1" and suite.get("tests") == "4"
    failure = suite.find("testcase/failure")
    assert failure.get("type") == "critical" and "removed: B" in failure.get("message")
    assert {c.get("name") for c in suite.iter("testcase")} >= {"A", "B", "C<&>"}


def test_junit_report_passes_without_alerts():
    suite = ET.fromstring(export_diff_junit(_diff(), [])).find("testsuite")
    assert suite.get("failures") == "0" and suite.find("testcase").get("name") == "no alert rule fired"


def test_diff_writes_several_report_formats(tmp_path, capsys):
    old, new = tmp_path / "old.csv", tmp_path / "new.csv"
    old.write_text("SKU,Price\nA,10.00\nB,5.00\n", encoding="utf-8")
    new.write_text("SKU,Price\nA,12.00\n", encoding="utf-8")
    paths = [tmp_path / name for name in ("r.html", "r.json", "r.md", "junit.xml")]
    args = ["diff", str(old), str(new), "--fail-on-alert"]
    for path in paths:
        args += ["--report", str(path)]
    assert main(args) == 1
    assert all(p.is_file() for p in paths)
    assert json.loads(paths[1].read_text(encoding="utf-8"))["counts"]["removed"] == 1
    junit = ET.parse(paths[3]).getroot().find("testsuite")
    assert int(junit.get("failures")) == 2  # removed B, A +20%


# --- MCP resources, prompts and get_reference ----------------------------------------------

def test_mcp_resources_prompts_and_reference_over_stdio():
    lines = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "id": 2, "method": "resources/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": "plumbscout://schema/config"}},
        {"jsonrpc": "2.0", "id": 4, "method": "resources/read", "params": {"uri": "plumbscout://examples/named_catalogue"}},
        {"jsonrpc": "2.0", "id": 5, "method": "prompts/list"},
        {"jsonrpc": "2.0", "id": 6, "method": "prompts/get",
         "params": {"name": "map_new_supplier", "arguments": {"path": "supplier.html"}}},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
         "params": {"name": "get_reference", "arguments": {"topic": "config-guide"}}},
        {"jsonrpc": "2.0", "id": 8, "method": "resources/read", "params": {"uri": "plumbscout://examples/nope"}},
        {"jsonrpc": "2.0", "id": 9, "method": "prompts/get", "params": {"name": "map_new_supplier", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 10, "method": "tools/call",
         "params": {"name": "get_reference", "arguments": {"topic": "bogus"}}},
        {"jsonrpc": "2.0", "id": 11, "method": "resources/templates/list"},
    ]
    proc = subprocess.run([sys.executable, "-m", "plumbscout", "mcp"], capture_output=True, text=True, timeout=60,
                          input="\n".join(json.dumps(m) for m in lines) + "\n")
    by_id = {a["id"]: a for a in map(json.loads, proc.stdout.splitlines())}
    assert "compare_price_lists" in by_id[1]["result"]["instructions"]
    uris = {r["uri"] for r in by_id[2]["result"]["resources"]}
    assert {"plumbscout://docs/config", "plumbscout://schema/config", "plumbscout://docs/skill",
            "plumbscout://docs/guide", "plumbscout://examples/named_catalogue"} <= uris
    for uri in uris:  # every listed resource is readable
        assert mcp.read_resource(uri)["text"]
    schema = json.loads(by_id[3]["result"]["contents"][0]["text"])
    assert schema["type"] == "object" and "alerts" in schema["properties"]
    example = json.loads(by_id[4]["result"]["contents"][0]["text"])
    assert example["column_indexes"] == {"sku": 0, "name": 1, "price": 2}
    assert {p["name"] for p in by_id[5]["result"]["prompts"]} == set(mcp.PROMPTS)
    assert "extract_prices" in by_id[6]["result"]["messages"][0]["content"]["text"]
    assert "decimal_separator" in json.loads(by_id[7]["result"]["content"][0]["text"])["text"]
    assert by_id[8]["error"]["code"] == -32002
    assert by_id[9]["error"]["code"] == -32602
    assert by_id[10]["result"]["isError"] is True
    assert by_id[11]["result"]["resourceTemplates"][0]["uriTemplate"] == "plumbscout://examples/{name}"


def test_schema_accepts_every_template_and_the_example_config():
    """The packaged schema's keys are the ones the loader knows, plus alerts."""
    from plumbscout.config import _KNOWN_KEYS

    schema = json.loads((REPO / "plumbscout" / "reference" / "config.schema.json").read_text(encoding="utf-8"))
    assert set(schema["properties"]) == _KNOWN_KEYS | {"alerts"}


def test_examples_topic_lists_templates():
    listed = mcp.get_reference("example")["examples"]
    assert "named_catalogue" in listed
    assert mcp.get_reference("example", "multi_currency")["config"]["schema"]["currency"] == "str"


# --- desktop app ---------------------------------------------------------------------------

@pytest.fixture
def window(tmp_path):
    from PySide6.QtCore import QSettings

    from plumbscout.config import PlumbScoutConfig
    from plumbscout.gui import create_application
    from plumbscout.ui.main_window import PlumbScoutMainWindow

    create_application(["plumbscout-test"])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    cfg = PlumbScoutConfig.from_dict({"history_dir": str(tmp_path / "h"), "cache_dir": str(tmp_path / "c")})
    win = PlumbScoutMainWindow(config=cfg, settings=settings,
                               providers_path=tmp_path / "p.json", settings_path=tmp_path / "s.json")
    yield win
    win.close()


def test_question_mark_opens_the_guide_and_tours_switch_screens(window):
    from PySide6.QtGui import QKeySequence

    assert QKeySequence("?") in window.action_guide.shortcuts()
    window.action_guide.trigger()
    guide = window._guide
    assert guide.isVisible() and guide.title_label.text() == TOURS[0].steps[0].title
    guide.tour_list.setCurrentRow(3)  # the Price Diff tour
    assert window.tabs.currentIndex() == window.TAB_DIFF
    for _ in range(len(TOURS[3].steps) - 1):
        guide.next_button.click()
    assert guide.title_label.text() == TOURS[3].steps[-1].title
    guide.next_button.click()  # last step of a tour: on to the next tour, the History screen
    assert guide.tour_list.currentRow() == 4 and window.tabs.currentIndex() == window.TAB_HISTORY
    assert guide.back_button.isEnabled() is False


def test_update_check_reports_in_the_status_bar(window, monkeypatch):
    from PySide6.QtWidgets import QApplication

    monkeypatch.delenv(updater.ENV_DISABLE, raising=False)
    thread = window.start_update_check(lambda: ("99.0.0", "https://github.com/plumbnote/plumbscout/releases"))
    thread.join(5)
    QApplication.processEvents()
    assert "99.0.0 is available" in window._status_label.text()


def test_update_check_can_be_turned_off(window, monkeypatch):
    monkeypatch.delenv(updater.ENV_DISABLE, raising=False)
    window.action_update_check.setChecked(False)
    assert window.start_update_check(lambda: pytest.fail("must not check")) is None
    window.action_update_check.setChecked(True)
    monkeypatch.setenv(updater.ENV_DISABLE, "1")
    assert window.start_update_check(lambda: pytest.fail("must not check")) is None


# --- distribution: action comment, server.json, plugin -------------------------------------

def _action_comment():
    import importlib.util

    spec = importlib.util.spec_from_file_location("action_comment", REPO / "scripts" / "action_comment.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_action_comment_updates_its_own_comment_only():
    module = _action_comment()
    calls = []
    mine = module.marker("plumbscout-report")

    def request(method, url, token, body=None):
        calls.append((method, url, body))
        if method == "GET":
            return 200, [{"id": 1, "body": "someone else"}, {"id": 7, "body": mine + "\nold"}]
        return 200, {}

    result = module.upsert_comment("t", "o/r", 5, "### new", "plumbscout-report", request=request)
    assert result == {"ok": True, "status": 200, "updated": True}
    assert calls[-1][0] == "PATCH" and calls[-1][1].endswith("/issues/comments/7")
    assert calls[-1][2]["body"].startswith(mine) and calls[-1][2]["body"].endswith("### new")


def test_action_comment_posts_when_new_and_reports_forbidden():
    module = _action_comment()
    posted = module.upsert_comment("t", "o/r", 5, "x", request=lambda m, u, t, b=None: (200, []) if m == "GET" else (201, {}))
    assert posted == {"ok": True, "status": 201, "updated": False}
    denied = module.upsert_comment("t", "o/r", 5, "x", request=lambda m, u, t, b=None: (403, None))
    assert denied["ok"] is False and denied["status"] == 403


def test_action_comment_skips_non_pull_request_events(tmp_path, monkeypatch, capsys):
    module = _action_comment()
    (tmp_path / "event.json").write_text(json.dumps({"ref": "refs/heads/main"}), encoding="utf-8")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(tmp_path / "event.json"))
    assert module.main([str(tmp_path / "summary.md")]) == 0
    assert "not a pull request" in capsys.readouterr().out


def test_registry_and_plugin_metadata_match_the_package():
    from plumbscout import __version__

    server = json.loads((REPO / "server.json").read_text(encoding="utf-8"))
    assert server["name"] == "io.github.plumbnote/plumbscout"
    assert server["version"] == server["packages"][0]["version"] == __version__
    assert server["packages"][0]["identifier"] == "plumbscout"
    assert server["packages"][0]["packageArguments"] == [{"type": "positional", "value": "mcp"}]
    assert "mcp-name: io.github.plumbnote/plumbscout" in (REPO / "README.md").read_text(encoding="utf-8")
    plugin = REPO / "plugins" / "plumbscout"
    for manifest in (plugin / "plugin.json", plugin / ".claude-plugin" / "plugin.json"):
        assert json.loads(manifest.read_text(encoding="utf-8"))["version"] == __version__
    servers = json.loads((plugin / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]
    assert servers["plumbscout"]["args"][-1] == "mcp"
    assert (plugin / "skills" / "plumbscout" / "SKILL.md").read_text(encoding="utf-8") == \
        mcp.SKILL_FILE.read_text(encoding="utf-8"), "copy plumbscout/skill/SKILL.md into the plugin"
    market = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert market["plugins"][0]["source"] == "./plugins/plumbscout"


# --- documentation website ------------------------------------------------------------------

def test_site_builds_without_broken_links(tmp_path):
    pytest.importorskip("markdown")
    import importlib.util

    spec = importlib.util.spec_from_file_location("build_site", REPO / "scripts" / "build_site.py")
    build_site = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_site)
    assert build_site.build(tmp_path / "site") == []
    site = tmp_path / "site"
    for page in ("index.html", "QUICKSTART.html", "CONNECT_YOUR_AGENT.html", "TROUBLESHOOTING.html",
                 "PRIVACY.html", "BENCHMARK.html", "configuration.html", "blog/index.html"):
        assert (site / page).is_file(), page
    assert "2026-12-13-plumbscout-1-2-0.html" in (site / "blog" / "index.html").read_text(encoding="utf-8")
    quickstart = (site / "QUICKSTART.html").read_text(encoding="utf-8")
    assert 'href="configuration.html"' in quickstart and 'href="CONNECT_YOUR_AGENT.html"' in quickstart


def test_benchmark_page_quotes_the_recorded_run():
    result = json.loads((REPO / "docs" / "benchmark" / "2026-12-13-windows.json").read_text(encoding="utf-8"))
    page = (REPO / "docs" / "BENCHMARK.md").read_text(encoding="utf-8")
    def ms(value):  # the page rounds half up
        return f"{int(value + 0.5):,}"

    for row in result["engine"]:
        assert f"| {row['rows']:,} | {row['format'].upper()} | {ms(row['read_ms'])} | {ms(row['diff_ms'])} |" in page
    assert result["machine"]["cpu"].split()[-1] in page
