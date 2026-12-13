"""Post or update one PlumbScout results comment on the current pull request (used by action.yml).

Needs ``pull-requests: write``. On pull requests from forks the token is read-only: it warns and
exits 0 instead of failing the job. Standard library only.

Usage: python action_comment.py SUMMARY.md [KEY]
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Optional

API = "https://api.github.com"


def marker(key: str) -> str:
    safe = re.sub(r"[^\w.-]", "_", str(key))
    return f"<!-- plumbscout-report:{safe} -->"


def _request(method: str, url: str, token: str, body: Optional[Dict[str, Any]] = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "plumbscout-action",
        **({"Content-Type": "application/json"} if data else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as exc:
        return exc.code, None


def upsert_comment(token: str, repo: str, number: int, body: str, key: str = "default",
                   request: Callable[..., Any] = _request) -> Dict[str, Any]:
    """Update the comment carrying this key's marker, or post a new one."""
    tag = marker(key)
    text = f"{tag}\n{body}"[:65000]
    existing = None
    for page in range(1, 11):
        status, comments = request("GET", f"{API}/repos/{repo}/issues/{number}/comments?per_page=100&page={page}", token)
        if status != 200:
            return {"ok": False, "status": status}
        existing = next((c for c in comments if str(c.get("body") or "").startswith(tag)), None)
        if existing or len(comments) < 100:
            break
    if existing:
        status, _ = request("PATCH", f"{API}/repos/{repo}/issues/comments/{existing['id']}", token, {"body": text})
    else:
        status, _ = request("POST", f"{API}/repos/{repo}/issues/{number}/comments", token, {"body": text})
    return {"ok": status in (200, 201), "status": status, "updated": existing is not None}


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    summary, key = args[0], (args[1] if len(args) > 1 else "default")
    try:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as fh:
            number = (json.load(fh).get("pull_request") or {}).get("number")
        if not number:
            print("PlumbScout: not a pull request event; skipping the comment.")
            return 0
        with open(summary, encoding="utf-8") as fh:
            body = fh.read()
        result = upsert_comment(os.environ["GITHUB_TOKEN"], os.environ["GITHUB_REPOSITORY"], number, body, key)
    except (OSError, KeyError, ValueError) as exc:
        print(f"::warning title=PlumbScout::Could not comment on the pull request: {exc}")
        return 0
    if result["ok"]:
        print(f"PlumbScout: {'updated' if result['updated'] else 'posted'} the results comment on #{number}.")
    else:
        print(f"::warning title=PlumbScout::Could not comment on the pull request (HTTP {result['status']}). "
              'Grant "pull-requests: write", or ignore this on pull requests from forks.')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
