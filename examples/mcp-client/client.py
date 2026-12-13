"""Talk to PlumbScout's MCP server the way an AI app does: start `plumbscout mcp`, then send JSON-RPC.

Run from this folder:  python client.py
It compares the two price lists of ../diff-two-price-lists and prints what an agent would see.
"""

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LISTS = HERE.parent / "diff-two-price-lists"


def main() -> int:
    server = subprocess.Popen([sys.executable, "-m", "plumbscout", "mcp"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, text=True, encoding="utf-8")
    next_id = 0

    def ask(method, params=None):
        nonlocal next_id
        next_id += 1
        server.stdin.write(json.dumps({"jsonrpc": "2.0", "id": next_id, "method": method, "params": params or {}}) + "\n")
        server.stdin.flush()
        answer = json.loads(server.stdout.readline())
        if "error" in answer:
            raise RuntimeError(answer["error"]["message"])
        return answer["result"]

    init = ask("initialize", {"protocolVersion": "2025-06-18", "clientInfo": {"name": "example", "version": "1"}})
    server.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
    print(f"Connected to {init['serverInfo']['name']} {init['serverInfo']['version']}")
    print("Tools:    ", ", ".join(t["name"] for t in ask("tools/list")["tools"]))
    print("Prompts:  ", ", ".join(p["name"] for p in ask("prompts/list")["prompts"]))
    print("Resources:", ", ".join(r["uri"] for r in ask("resources/list")["resources"][:4]), "...")

    result = ask("tools/call", {"name": "compare_price_lists", "arguments": {
        "old": str(LISTS / "old.csv"), "new": str(LISTS / "new.csv"), "config": str(LISTS / "scout.json")}})
    report = json.loads(result["content"][0]["text"])
    print("\ncompare_price_lists counts:", report["counts"])
    for alert in report["alerts"]:
        print(f"  alert [{alert['severity']}] {alert['message']}")
    server.stdin.close()
    server.wait(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
