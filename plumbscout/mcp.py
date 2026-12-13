"""PlumbScout for AI agents: a local stdio MCP server, client setup and the packaged Claude skill.

Newline-delimited JSON-RPC 2.0 on stdin/stdout, standard library only. Every tool reads local
files; none fetches a URL, sends a webhook or writes to a snapshot history. Resources and the
get_reference tool serve the packaged docs, config schema and template configs; prompts give
clients ready-made starting points.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, BinaryIO, Callable, Dict, List, Optional

from . import __version__
from .alerts import AlertRules, evaluate_diff_alerts
from .config import PlumbScoutConfig, load_config
from .diff_service import _extract, compute_detailed_diff, csv_as_html_table, export_diff_text
from .retrieval import decode_html
from .snapshot import SnapshotHistory

APP, MODULE = "plumbscout", "plumbscout"
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")  # newest first
SKILL_FILE = Path(__file__).with_name("skill") / "SKILL.md"
REFERENCE_DIR = Path(__file__).with_name("reference")
INSTRUCTIONS = (
    "PlumbScout compares supplier price lists saved on this computer (.html pages with a table, or .csv "
    "files). Typical flow: extract_prices on a new file to check the column mapping (pass a config for "
    "layouts other than sku in column 0 and price in column 1; read plumbscout://docs/config and "
    "plumbscout://schema/config, or call get_reference if resources are unavailable), then "
    "compare_price_lists for what changed, or show_history for a tracked supplier. Every tool reads local "
    "files only: nothing is fetched, sent or saved. Quote prices and product keys exactly as returned."
)


class ToolError(Exception):
    """A tool failed for a reason the agent can act on; returned as isError, never raised to the client."""


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


def _file(value: str, what: str) -> Path:
    path = Path(value).expanduser().resolve()
    if not path.is_file():
        raise ToolError(f"{what} not found: {path}")
    return path


def _config(value: Optional[str]) -> PlumbScoutConfig:
    """The config file's settings, else the defaults (`sku` in column 0, `price` in column 1)."""
    if value is None:
        from .cli import DEFAULT_CONFIG  # late import: cli imports this module
        return PlumbScoutConfig.from_dict(dict(DEFAULT_CONFIG))
    return load_config(_file(value, "config file"))


def _read_table(path: Path) -> str:
    """HTML of a saved page, or a CSV turned into one HTML table so the same extractor reads both."""
    text, _guess = decode_html(path.read_bytes())
    return csv_as_html_table(text) if path.suffix.lower() == ".csv" else text


def _records(path: Path, cfg: PlumbScoutConfig) -> "tuple[list, list, list]":
    return _extract(_read_table(path), cfg)


def extract_prices(path: str, config: Optional[str] = None) -> Dict[str, Any]:
    records, warnings, unreadable = _records(_file(path, "price list"), _config(config))
    return {"products": [r["data"] for r in records], "count": len(records),
            "unreadable_rows": unreadable, "warnings": [w for w in warnings if w not in unreadable]}


def compare_price_lists(old: str, new: str, config: Optional[str] = None) -> Dict[str, Any]:
    cfg = _config(config)
    old_records = _records(_file(old, "old price list"), cfg)[0]
    new_records, warnings, unreadable = _records(_file(new, "new price list"), cfg)
    diff = compute_detailed_diff(new_records, old_records, cfg.extraction.price_fields)
    alerts = evaluate_diff_alerts(diff, AlertRules.from_dict(cfg.extras.get("alerts")))
    return {
        "counts": diff["counts"],
        "added": [r["current_data"] for r in diff["rows"] if r["status"] == "added"],
        "removed": [r["previous_data"] for r in diff["rows"] if r["status"] == "removed"],
        "changed": [{k: r[k] for k in ("unique_key", "previous_data", "current_data", "changed_fields",
                                       "price_deltas", "currency_changed", "price_missing")}
                    for r in diff["rows"] if r["status"] == "changed"],
        "alerts": [{"severity": a.severity, "rule": a.rule, "message": a.message} for a in alerts],
        "unreadable_rows_in_new": unreadable,
        "summary": export_diff_text(diff, cfg.extraction.price_fields),
    }


def show_history(config: str, limit: int = 5) -> Dict[str, Any]:
    if limit < 1:
        raise ToolError("limit must be at least 1")
    cfg = _config(config)
    history = SnapshotHistory(cfg.snapshot)  # read-only: listing and loading never write
    snapshots = history.list_snapshots()[:limit + 1]  # one more, so the oldest shown has its changes too
    changes = []
    for newer, older in zip(snapshots, snapshots[1:]):
        current, previous = history.load_snapshot(newer["id"]), history.load_snapshot(older["id"])
        if not (isinstance(current, dict) and isinstance(previous, dict)):
            continue
        diff = compute_detailed_diff(current.get("records") or [], previous.get("records") or [],
                                     cfg.extraction.price_fields)
        changes.append({"from": older["id"], "to": newer["id"], "counts": diff["counts"],
                        "summary": export_diff_text(diff, cfg.extraction.price_fields)})
    return {"history_dir": str(cfg.snapshot.history_dir),
            "snapshots": [{k: s[k] for k in ("id", "created_at", "record_count")} for s in snapshots[:limit]],
            "changes": changes[:limit]}


def run_demo() -> Dict[str, Any]:
    from .demo import run_demo as demo

    out = Path(tempfile.mkdtemp(prefix="plumbscout-demo-"))
    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        code = demo(out)
    if code != 0:
        raise ToolError(f"the bundled demo failed (exit {code}):\n{printed.getvalue()}")
    return {"folder": str(out), "config": str(out / "demo-config.json"),
            "old": str(out / "supplier-last-week.html"), "new": str(out / "supplier-this-week.html"),
            "report": str(out / "report.html"), "output": printed.getvalue()}


# ---------------------------------------------------------------------------
# Reference material: resources, and get_reference for tools-only clients
# ---------------------------------------------------------------------------

def _template_ids() -> List[str]:
    from .templates import list_templates
    return [t.id for t in list_templates()]


def _example(name: str) -> str:
    from .cli import template_config  # late import: cli imports this module
    config = template_config(name)
    if config is None:
        raise ToolError(f"unknown example {name!r}; choose from {', '.join(_template_ids())}")
    return json.dumps(config, indent=2) + "\n"


def _guide_text() -> str:
    from .guide import render_text
    return render_text()


# uri -> (name, title, mime type, reader)
STATIC_RESOURCES: Dict[str, "tuple[str, str, str, Callable[[], str]]"] = {
    "plumbscout://docs/config": ("config-guide", "Config reference", "text/markdown",
                                 lambda: (REFERENCE_DIR / "config.md").read_text(encoding="utf-8")),
    "plumbscout://schema/config": ("config-schema", "Config JSON Schema", "application/schema+json",
                                   lambda: (REFERENCE_DIR / "config.schema.json").read_text(encoding="utf-8")),
    "plumbscout://docs/skill": ("skill", "How an agent should use PlumbScout", "text/markdown",
                                lambda: SKILL_FILE.read_text(encoding="utf-8")),
    "plumbscout://docs/guide": ("guide", "Step-by-step guide to the app and CLI", "text/plain", _guide_text),
}
EXAMPLE_PREFIX = "plumbscout://examples/"
TOPICS = {"config-guide": "plumbscout://docs/config", "config-schema": "plumbscout://schema/config",
          "skill": "plumbscout://docs/skill", "guide": "plumbscout://docs/guide"}


def resource_list() -> List[Dict[str, Any]]:
    static = [{"uri": uri, "name": name, "title": title, "mimeType": mime}
              for uri, (name, title, mime, _read) in STATIC_RESOURCES.items()]
    return static + [{"uri": EXAMPLE_PREFIX + tid, "name": f"example-{tid}", "mimeType": "application/json",
                      "title": f"Example config: {tid}"} for tid in _template_ids()]


def read_resource(uri: str) -> Dict[str, Any]:
    """{uri, mimeType, text} of one resource; ToolError when there is no such resource."""
    if uri in STATIC_RESOURCES:
        _name, _title, mime, read = STATIC_RESOURCES[uri]
        return {"uri": uri, "mimeType": mime, "text": read()}
    if uri.startswith(EXAMPLE_PREFIX):
        return {"uri": uri, "mimeType": "application/json", "text": _example(uri[len(EXAMPLE_PREFIX):])}
    raise ToolError(f"unknown resource {uri!r}")


def get_reference(topic: str, example: Optional[str] = None) -> Dict[str, Any]:
    if topic == "example":
        if not example:
            return {"examples": _template_ids(), "hint": "pass example=<name> to read one"}
        return {"example": example, "config": json.loads(_example(example))}
    if topic not in TOPICS:
        raise ToolError(f"unknown topic {topic!r}; choose from {', '.join([*TOPICS, 'example'])}")
    return {"topic": topic, "text": read_resource(TOPICS[topic])["text"]}


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

PROMPTS: Dict[str, "tuple[str, List[Dict[str, Any]], Callable[..., str]]"] = {
    "compare_supplier_lists": (
        "Explain what changed between two saved price lists of one supplier.",
        [{"name": "old", "description": "Older price list file (.html or .csv)", "required": True},
         {"name": "new", "description": "Newer price list file (.html or .csv)", "required": True},
         {"name": "config", "description": "PlumbScout config JSON (optional)", "required": False}],
        lambda old, new, config=None: (
            f"Use the PlumbScout tool compare_price_lists with old={old!r}, new={new!r}"
            + (f", config={config!r}" if config else "") + ". Then tell me, in this order: the alerts that "
            "fired; the biggest price rises and drops with old and new prices and percentages; products added "
            "and removed. If unreadable_rows_in_new is not empty, say that removed products may only be "
            "unreadable rows. Quote prices exactly as returned and do not guess any."),
    ),
    "map_new_supplier": (
        "Check that PlumbScout reads a new supplier's price list correctly and suggest a config.",
        [{"name": "path", "description": "Saved price list file (.html or .csv)", "required": True}],
        lambda path: (
            f"Use the PlumbScout tool extract_prices on {path!r}. If the products or prices look wrong or many "
            "rows are unreadable, read the resource plumbscout://docs/config (or call get_reference with "
            "topic config-guide) and the examples (get_reference topic example), then propose a config JSON "
            "whose column_indexes match this table, and check it with extract_prices again before showing it."),
    ),
    "price_history_report": (
        "Summarise the recent price history of a tracked supplier.",
        [{"name": "config", "description": "PlumbScout config JSON of the tracked supplier", "required": True}],
        lambda config: (
            f"Use the PlumbScout tool show_history with config={config!r}. Summarise each change between "
            "snapshots (when, what was added, removed and changed), then the overall trend. "
            "Use only the numbers the tool returned."),
    ),
}


def prompt_list() -> List[Dict[str, Any]]:
    return [{"name": name, "description": text, "arguments": args} for name, (text, args, _build) in PROMPTS.items()]


def get_prompt(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    text, args, build = PROMPTS[name]
    missing = [a["name"] for a in args if a["required"] and not arguments.get(a["name"])]
    unknown = [k for k in arguments if k not in {a["name"] for a in args}]
    if missing or unknown:
        raise ToolError(f"missing arguments {missing}" if missing else f"unknown arguments {unknown}")
    if not all(isinstance(v, str) for v in arguments.values()):
        raise ToolError("prompt arguments must be strings")
    return {"description": text,
            "messages": [{"role": "user", "content": {"type": "text", "text": build(**arguments)}}]}


_PATH = {"type": "string", "minLength": 1}
_CONFIG = {"type": "string", "minLength": 1,
           "description": "PlumbScout config JSON (schema and column mapping); default: sku in column 0, price in column 1"}

TOOLS: Dict[str, "tuple[Callable[..., Dict[str, Any]], str, Dict[str, Any]]"] = {
    "extract_prices": (
        extract_prices,
        "Read the products and prices from a saved supplier price list (an .html page or a .csv file) on this "
        "computer. Returns the products, plus the rows that could not be read. Use it to check a column mapping "
        "or to answer 'what does this list cost'.",
        {"path": {**_PATH, "description": "Saved price list: .html/.htm page or .csv file"}, "config": _CONFIG},
    ),
    "compare_price_lists": (
        compare_price_lists,
        "Compare two saved supplier price lists (old and new, .html or .csv) and return what was added, removed "
        "and changed, with price amounts and percentages, plus the alerts the config's rules raise. Nothing is saved.",
        {"old": {**_PATH, "description": "Older price list file"},
         "new": {**_PATH, "description": "Newer price list file"}, "config": _CONFIG},
    ),
    "show_history": (
        show_history,
        "Show the most recent stored snapshots of a tracked price list and what changed between them. "
        "Read-only: it never scans or saves.",
        {"config": {**_PATH, "description": "PlumbScout config JSON whose history_dir to read"},
         "limit": {"type": "integer", "minimum": 1, "description": "How many snapshots to show (default 5)"}},
    ),
    "run_demo": (
        run_demo,
        "Run PlumbScout's offline demo on two bundled sample price lists in a new temporary folder and return "
        "its summary and the file paths (sample lists, config, reports), which the other tools can then read.",
        {},
    ),
    "get_reference": (
        get_reference,
        "Read PlumbScout reference text: the config guide, the config JSON Schema, the agent skill, the "
        "step-by-step guide, or a bundled example config (topic example; omit example to list them). "
        "Same content as the plumbscout:// resources, for clients that only support tools.",
        {"topic": {"type": "string", "enum": [*TOPICS, "example"], "description": "What to read"},
         "example": {"type": "string", "minLength": 1, "description": "Example name, with topic example"}},
    ),
}


def _required(fn: Callable[..., Any]) -> List[str]:
    code = fn.__code__
    return list(code.co_varnames[:code.co_argcount - len(fn.__defaults__ or ())])


def tool_list() -> List[Dict[str, Any]]:
    return [{"name": name, "description": text,
             "inputSchema": {"type": "object", "properties": props, "required": _required(fn),
                             "additionalProperties": False}}
            for name, (fn, text, props) in TOOLS.items()]


def _check(arguments: Dict[str, Any], props: Dict[str, Any], required: List[str]) -> Optional[str]:
    for key in required:
        if key not in arguments:
            return f"missing required argument {key!r}"
    for key, value in arguments.items():
        if key not in props:
            return f"unknown argument {key!r}"
        kind = props[key]["type"]
        if kind == "string" and (not isinstance(value, str) or not value):
            return f"{key} must be a non-empty string"
        if "enum" in props[key] and value not in props[key]["enum"]:
            return f"{key} must be one of {', '.join(props[key]['enum'])}"
        if kind == "integer" and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
            return f"{key} must be a whole number of at least 1"
    return None


def call_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    fn, _text, props = TOOLS[name]
    problem = _check(arguments, props, _required(fn))
    try:
        if problem:
            raise ToolError(problem)
        text, is_error = json.dumps(fn(**arguments), indent=2, ensure_ascii=False), False
    except Exception as exc:  # noqa: BLE001 - a failed tool is an answer, never a crashed server
        text, is_error = f"{name} failed: {exc}", True
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


# ---------------------------------------------------------------------------
# JSON-RPC over stdio
# ---------------------------------------------------------------------------


def _ok(ident: Any, result: Dict[str, Any]) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def _error(ident: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}


def handle(message: Any) -> Optional[Dict[str, Any]]:
    """Answer one JSON-RPC message; notifications and client responses get no answer."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" \
            or not isinstance(message.get("method"), str):
        if isinstance(message, dict) and "method" not in message and ("result" in message or "error" in message):
            return None
        return _error(None, -32600, "Invalid request")
    if "id" not in message:
        return None  # notifications/initialized, notifications/cancelled, ...
    ident, method, params = message["id"], message["method"], message.get("params") or {}
    if not isinstance(params, dict):
        return _error(ident, -32602, "params must be an object")
    if method == "initialize":
        wanted = params.get("protocolVersion")
        return _ok(ident, {"protocolVersion": wanted if wanted in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                           "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                           "serverInfo": {"name": APP, "title": "PlumbScout", "version": __version__},
                           "instructions": INSTRUCTIONS})
    if method == "ping":
        return _ok(ident, {})
    if method == "tools/list":
        return _ok(ident, {"tools": tool_list()})
    if method == "tools/call":
        name, arguments = params.get("name"), params.get("arguments") or {}
        if not isinstance(name, str) or name not in TOOLS:
            return _error(ident, -32602, f"Unknown tool: {name!r}")
        if not isinstance(arguments, dict):
            return _error(ident, -32602, "arguments must be an object")
        return _ok(ident, call_tool(name, arguments))
    if method == "resources/list":
        return _ok(ident, {"resources": resource_list()})
    if method == "resources/templates/list":
        return _ok(ident, {"resourceTemplates": [{"uriTemplate": EXAMPLE_PREFIX + "{name}", "name": "example",
                                                  "title": "Example config", "mimeType": "application/json"}]})
    if method == "resources/read":
        try:
            return _ok(ident, {"contents": [read_resource(str(params.get("uri")))]})
        except ToolError as exc:
            return _error(ident, -32002, str(exc))
    if method == "prompts/list":
        return _ok(ident, {"prompts": prompt_list()})
    if method == "prompts/get":
        name, arguments = params.get("name"), params.get("arguments") or {}
        if name not in PROMPTS:
            return _error(ident, -32602, f"Unknown prompt: {name!r}")
        if not isinstance(arguments, dict):
            return _error(ident, -32602, "arguments must be an object")
        try:
            return _ok(ident, get_prompt(name, arguments))
        except ToolError as exc:
            return _error(ident, -32602, str(exc))
    return _error(ident, -32601, f"Method not found: {method}")


def serve(stdin: BinaryIO, stdout: BinaryIO) -> None:
    """Answer messages until stdin closes. Anything printed by the engine goes to stderr, not stdout."""
    with contextlib.redirect_stdout(sys.stderr):
        for line in stdin:
            if not line.strip():
                continue
            try:
                message = json.loads(line.decode("utf-8"))
            except (ValueError, RecursionError):
                answer = _error(None, -32700, "Parse error")
            else:
                try:
                    answer = handle(message)
                except Exception as exc:  # noqa: BLE001 - one bad message must not end the session
                    print(f"plumbscout: internal error: {exc!r}", file=sys.stderr)
                    answer = _error(message.get("id") if isinstance(message, dict) else None, -32603,
                                    "Internal error")
            if answer is not None:
                stdout.write(json.dumps(answer).encode("utf-8") + b"\n")
                stdout.flush()


# ---------------------------------------------------------------------------
# Client setup and the skill
# ---------------------------------------------------------------------------

CLIENTS = ("claude-desktop", "cursor", "gemini", "claude-code", "codex", "opencode", "vscode")


class SetupError(Exception):
    """A client file PlumbScout will not touch; exit 2 with this one-line hint."""


def _server_args() -> List[str]:
    # The standalone PlumbScout.exe runs `mcp` itself; a Python install runs the module.
    return ["mcp"] if getattr(sys, "frozen", False) else ["-m", MODULE, "mcp"]


def server_entry() -> Dict[str, Any]:
    return {"command": sys.executable, "args": _server_args()}


def config_file(client: str) -> Optional[Path]:
    """The JSON file setup writes for this client, or None for clients it only prints a command for."""
    home = Path.home()
    if client == "claude-desktop":
        if sys.platform == "win32":
            return Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "Claude" / "claude_desktop_config.json"
        if sys.platform == "darwin":
            return home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
        return home / ".config" / "Claude" / "claude_desktop_config.json"
    return {"cursor": home / ".cursor" / "mcp.json", "gemini": home / ".gemini" / "settings.json"}.get(client)


def _command_line() -> str:
    exe = sys.executable
    return f'"{exe}"' if " " in exe else exe


def instructions(client: str) -> str:
    """What `mcp setup --client X --print` shows: the JSON to add, or the command to run."""
    entry, cmd = server_entry(), " ".join([_command_line(), *_server_args()])
    commands = {"claude-code": f"claude mcp add --scope user {APP} -- {cmd}",
                "codex": f"codex mcp add {APP} -- {cmd}",
                "opencode": f"opencode mcp add {APP} -- {cmd}"}
    if client in commands:
        return commands[client]
    if client == "vscode":
        return json.dumps({"servers": {APP: {"type": "stdio", **entry}}}, indent=2)
    return json.dumps({"mcpServers": {APP: entry}}, indent=2)


def _read_json_object(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig") or "{}")
    except (ValueError, OSError) as exc:
        raise SetupError(f"{path} is not valid JSON ({exc}); fix or remove it, then run this again") from exc
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
        raise SetupError(f"{path} is not a JSON object with an \"mcpServers\" object; fix it, then run this again")
    return data


def write_atomic(path: Path, text: str) -> None:
    """Back up an existing file to <name>.bak, then replace it in one step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def setup(client: str) -> Path:
    """Add or update the plumbscout server in the client's JSON file, keeping everything else."""
    path = config_file(client)
    assert path is not None, client
    data = _read_json_object(path) if path.exists() else {}
    data.setdefault("mcpServers", {})[APP] = server_entry()
    write_atomic(path, json.dumps(data, indent=2) + "\n")
    return path


def cmd_mcp_setup(client: Optional[str], print_only: bool) -> int:
    names = {"claude-desktop": "Claude Desktop", "cursor": "Cursor", "gemini": "Gemini CLI",
             "claude-code": "Claude Code", "codex": "Codex", "opencode": "OpenCode", "vscode": "VS Code"}
    if client is None:
        print("Connect PlumbScout to an AI app (nothing has been changed):\n")
        for name in CLIENTS:
            target = config_file(name)
            action = f"adds \"{APP}\" to {target}" if target else (
                "prints the .vscode/mcp.json entry" if name == "vscode" else "prints the command to run")
            print(f"  plumbscout mcp setup --client {name:<15}{action}")
        print("\nAdd --print to see the entry without changing any file.")
        return 0
    if print_only or config_file(client) is None:
        if client == "vscode":
            print("Add this to .vscode/mcp.json in your project (or run \"MCP: Add Server\"):")
        elif config_file(client) is None:
            print(f"Run this to add PlumbScout to {names[client]}:")
        print(instructions(client))
        return 0
    try:
        path = setup(client)
    except SetupError as exc:
        print(f"plumbscout: error: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote the \"{APP}\" server to {path}\nRestart {names[client]} to load it.")
    return 0


def cmd_skill(action: str) -> int:
    if action == "path":
        print(SKILL_FILE)
        if getattr(sys, "frozen", False) and Path(sys.executable).parent not in SKILL_FILE.parents:
            print("note: the one-file exe unpacks this copy to a temporary folder that is removed when it "
                  "exits; run 'skill install' to keep one.", file=sys.stderr)
        return 0
    target = Path.home() / ".claude" / "skills" / APP / "SKILL.md"
    write_atomic(target, SKILL_FILE.read_text(encoding="utf-8"))
    print(f"Installed the PlumbScout skill to {target}\nClaude Code picks it up in the next session.")
    return 0


def cmd_mcp_serve() -> int:
    try:
        serve(sys.stdin.buffer, sys.stdout.buffer)
    except (BrokenPipeError, KeyboardInterrupt):
        pass
    return 0
