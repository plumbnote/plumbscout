"""PlumbScout's MCP server, client setup and packaged skill."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from plumbscout import mcp
from plumbscout.cli import main


def _rpc(*messages, timeout=60):
    """Send raw lines to `python -m plumbscout mcp` and return the parsed answers."""
    lines = [m if isinstance(m, str) else json.dumps(m) for m in messages]
    proc = subprocess.run([sys.executable, "-m", "plumbscout", "mcp"], input="\n".join(lines) + "\n",
                          capture_output=True, text=True, timeout=timeout)
    assert proc.returncode == 0, proc.stderr
    return [json.loads(line) for line in proc.stdout.splitlines()]


def _call(ident, name, arguments=None):
    return {"jsonrpc": "2.0", "id": ident, "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}}}


def test_subprocess_round_trip(tmp_path):
    old, new = tmp_path / "old.csv", tmp_path / "new.csv"
    old.write_text("SKU,Price\nA-1,10.00\nB-2,20.00\n", encoding="utf-8")
    new.write_text("SKU,Price\nA-1,11.00\nC-3,5.00\n", encoding="utf-8")
    answers = _rpc(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        _call(3, "compare_price_lists", {"old": str(old), "new": str(new)}),
        _call(4, "extract_prices", {"path": str(tmp_path / "missing.html")}),
        "{not json",
        {"jsonrpc": "2.0", "id": 5, "method": "ping"},
        {"jsonrpc": "2.0", "id": 6, "method": "completion/complete"},
    )
    by_id = {a.get("id"): a for a in answers}
    assert len(answers) == 7  # the notification gets no answer
    init = by_id[1]["result"]
    assert init["protocolVersion"] == "2024-11-05" and init["capabilities"] == {"tools": {}, "resources": {}, "prompts": {}}
    assert init["serverInfo"]["name"] == "plumbscout"

    tools = {t["name"]: t for t in by_id[2]["result"]["tools"]}
    assert set(tools) == {"extract_prices", "compare_price_lists", "show_history", "run_demo", "get_reference"}
    for tool in tools.values():
        assert tool["description"] and tool["inputSchema"]["additionalProperties"] is False
    assert tools["compare_price_lists"]["inputSchema"]["required"] == ["old", "new"]

    result = by_id[3]["result"]
    assert result["isError"] is False
    report = json.loads(result["content"][0]["text"])
    assert report["counts"]["added"] == 1 and report["counts"]["removed"] == 1
    assert report["changed"][0]["price_deltas"]["price"]["percent"] == 10.0
    assert [a["rule"] for a in report["alerts"]] == ["max_removed_count", "max_price_increase_pct"]

    failed = by_id[4]["result"]
    assert failed["isError"] is True and "not found" in failed["content"][0]["text"]
    assert by_id[None]["error"]["code"] == -32700
    assert by_id[5]["result"] == {}
    assert by_id[6]["error"]["code"] == -32601


def test_initialize_falls_back_to_latest_protocol():
    answer = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "1999"}})
    assert answer["result"]["protocolVersion"] == "2025-06-18"


@pytest.mark.parametrize("arguments, hint", [
    ({}, "missing required argument 'path'"),
    ({"path": "x.html", "url": "https://supplier.example"}, "unknown argument 'url'"),
    ({"path": 3}, "path must be a non-empty string"),
])
def test_arguments_are_checked_before_acting(arguments, hint):
    result = mcp.call_tool("extract_prices", arguments)
    assert result["isError"] is True and hint in result["content"][0]["text"]


def test_a_url_is_never_fetched(monkeypatch):
    from plumbscout import retrieval

    monkeypatch.setattr(retrieval.Retriever, "fetch", lambda *a, **k: pytest.fail("fetched a URL"))
    result = mcp.call_tool("extract_prices", {"path": "https://supplier.example/prices"})
    assert result["isError"] is True and "not found" in result["content"][0]["text"]


def test_demo_then_extract_and_history_read_only(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp.tempfile, "tempdir", str(tmp_path))  # keep the demo folder inside tmp_path
    demo = json.loads(mcp.call_tool("run_demo", {})["content"][0]["text"])
    assert Path(demo["folder"]).parent == tmp_path
    assert "No network access" in demo["output"] and Path(demo["report"]).is_file()

    extracted = mcp.extract_prices(demo["new"], demo["config"])
    assert extracted["count"] == 10
    assert extracted["unreadable_rows"] == ["Row 1 skipped: section heading 'Heating & plumbing'"]
    assert {"sku": "VALVE-15", "name": "Brass Ball Valve 15mm", "price_currency": "EUR",
            "price": "16.9"} in extracted["products"]

    compared = mcp.compare_price_lists(demo["old"], demo["new"], demo["config"])
    assert [p["sku"] for p in compared["removed"]] == ["FLUX-250"]
    assert any("VALVE-15" in a["message"] for a in compared["alerts"])

    # A history made by two real scans; show_history must not change it.
    from plumbscout.config import load_config
    from plumbscout.diff_service import run_scan_workflow

    config = tmp_path / "scout.json"
    config.write_text(Path(demo["config"]).read_text(encoding="utf-8"), encoding="utf-8")
    cfg = load_config(config)
    run_scan_workflow(demo["old"], cfg)
    run_scan_workflow(demo["new"], cfg)
    before = sorted(p.name for p in cfg.snapshot.history_dir.iterdir())
    shown = mcp.show_history(str(config), limit=5)
    assert len(shown["snapshots"]) == 2 and len(shown["changes"]) == 1
    assert shown["changes"][0]["counts"]["removed"] == 1
    assert sorted(p.name for p in cfg.snapshot.history_dir.iterdir()) == before


# --- setup -------------------------------------------------------------------


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    return tmp_path


@pytest.mark.parametrize("client", ["claude-desktop", "cursor", "gemini"])
def test_setup_writes_a_fresh_file(home, client, capsys):
    assert main(["mcp", "setup", "--client", client]) == 0
    path = mcp.config_file(client)
    assert str(path).startswith(str(home))
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"mcpServers": {"plumbscout": {"command": sys.executable, "args": ["-m", "plumbscout", "mcp"]}}}
    assert "Restart" in capsys.readouterr().out


def test_setup_merges_keeps_others_and_is_idempotent(home):
    path = mcp.config_file("gemini")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"theme": "dark", "mcpServers": {"other": {"command": "x"}}}), encoding="utf-8")
    assert main(["mcp", "setup", "--client", "gemini"]) == 0
    first = path.read_text(encoding="utf-8")
    assert main(["mcp", "setup", "--client", "gemini"]) == 0
    assert path.read_text(encoding="utf-8") == first
    data = json.loads(first)
    assert data["theme"] == "dark" and set(data["mcpServers"]) == {"other", "plumbscout"}
    assert (path.parent / "settings.json.bak").is_file()


@pytest.mark.parametrize("content", ["{broken", '{"mcpServers": []}'])
def test_setup_refuses_a_file_it_cannot_merge(home, content, capsys):
    path = mcp.config_file("cursor")
    path.parent.mkdir(parents=True)
    path.write_text(content, encoding="utf-8")
    assert main(["mcp", "setup", "--client", "cursor"]) == 2
    assert path.read_text(encoding="utf-8") == content
    err = capsys.readouterr().err
    assert err.startswith("plumbscout: error:") and "run this again" in err and len(err.splitlines()) == 1


@pytest.mark.parametrize("client, expected", [
    ("claude-code", "claude mcp add --scope user plumbscout -- "),
    ("codex", "codex mcp add plumbscout -- "),
    ("opencode", "opencode mcp add plumbscout -- "),
    ("vscode", '"type": "stdio"'),
])
def test_print_only_clients_write_nothing(home, client, expected, capsys):
    assert main(["mcp", "setup", "--client", client]) == 0
    out = capsys.readouterr().out
    assert expected in out and "plumbscout" in out
    assert not any(home.rglob("*.json"))


def test_print_flag_and_listing_change_nothing(home, capsys):
    assert main(["mcp", "setup", "--client", "claude-desktop", "--print"]) == 0
    assert json.loads(capsys.readouterr().out)["mcpServers"]["plumbscout"]["args"] == ["-m", "plumbscout", "mcp"]
    assert main(["mcp", "setup"]) == 0
    listing = capsys.readouterr().out
    assert all(f"--client {c}" in listing for c in mcp.CLIENTS)
    assert not any(home.rglob("*.json"))


# --- skill -------------------------------------------------------------------


def test_packaged_skill_has_valid_frontmatter():
    text = mcp.SKILL_FILE.read_text(encoding="utf-8")
    head, body = text.split("---\n", 2)[1:]
    fields = dict(line.split(": ", 1) for line in head.strip().splitlines())
    assert fields["name"] == "plumbscout" and len(fields["description"]) > 40
    assert len(body.strip().splitlines()) <= 80
    for tool in mcp.TOOLS:
        assert f"`{tool}(" in body


def test_skill_install_and_path(home, capsys):
    assert main(["skill", "path"]) == 0
    assert Path(capsys.readouterr().out.strip()) == mcp.SKILL_FILE
    assert main(["skill", "install"]) == 0
    installed = home / ".claude" / "skills" / "plumbscout" / "SKILL.md"
    assert installed.read_text(encoding="utf-8") == mcp.SKILL_FILE.read_text(encoding="utf-8")
    assert main(["skill", "install"]) == 0
    assert installed.with_name("SKILL.md.bak").is_file()
