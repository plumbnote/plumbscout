"""Offscreen startup smoke test for the packaged PlumbScout executable."""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Sequence


def _kill_process_tree(proc: subprocess.Popen) -> None:
    """Terminate proc and all descendant processes (handles PyInstaller --onefile children)."""
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            proc.kill()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def smoke_test_executable(
    exe_path: Path,
    *,
    timeout: float = 60.0,
    extra_args: Sequence[str] = ("--smoke-test",),
) -> tuple[bool, str]:
    """Run exe_path with --smoke-test under QT_QPA_PLATFORM=offscreen and require clean exit 0.

    Proves the packaged app actually starts, creates/shows the main window, and exits 0
    (allowing PyInstaller --onefile bootloaders to clean up _MEI* temp directories).
    On timeout, kills the full process tree so no child processes leak.
    """
    target = Path(exe_path)
    if not target.is_file():
        return False, f"Executable not found: {target}"

    env = os.environ.copy()
    env.setdefault("QT_QPA_PLATFORM", "offscreen")

    popen_kwargs: dict = {
        "env": env,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
    }
    if sys.platform != "win32":
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen([str(target), *extra_args], **popen_kwargs)
    try:
        stdout, stderr = proc.communicate(timeout=max(0.2, float(timeout)))
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc)
        return False, f"Executable timed out after {timeout:.1f}s without signaling clean exit."

    rc = proc.returncode
    err_text = stderr.decode("utf-8", errors="replace").strip()
    out_text = stdout.decode("utf-8", errors="replace").strip()
    if rc == 0:
        return True, f"Executable started and exited cleanly (code 0) within {timeout:.1f}s."
    detail = err_text or out_text or f"exited with code {rc}"
    return False, f"Executable failed smoke test (code {rc}): {detail}"


def smoke_test_agent_commands(command: Sequence[str], *, timeout: float = 60.0) -> tuple[bool, str]:
    """Check `<exe> skill path` prints the bundled SKILL.md and `<exe> mcp` answers `initialize`.

    ``command`` is the executable plus any leading arguments (``[sys.executable, "-m", "plumbscout"]``
    runs the same check against the source tree).
    """
    import json

    run = {"capture_output": True, "timeout": timeout, "check": False}
    try:
        skill = subprocess.run([*command, "skill", "path"], **run)
        skill_file = Path(skill.stdout.decode("utf-8", errors="replace").strip())
        # A one-file exe unpacks to a temporary folder that is gone once it exits, so check the path's shape.
        if skill.returncode != 0 or skill_file.parts[-3:] != ("plumbscout", "skill", "SKILL.md"):
            return False, f"'skill path' failed (code {skill.returncode}): {skill.stdout!r} {skill.stderr!r}"
        request = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                   "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "smoke", "version": "0"}}}
        mcp = subprocess.run([*command, "mcp"], input=(json.dumps(request) + "\n").encode(), **run)
    except subprocess.TimeoutExpired:
        return False, f"agent command timed out after {timeout:.1f}s"
    lines = mcp.stdout.decode("utf-8", errors="replace").splitlines()
    try:
        reply = json.loads(lines[0])
        name = reply["result"]["serverInfo"]["name"]
    except (IndexError, ValueError, KeyError, TypeError):
        return False, f"'mcp' gave no initialize reply (code {mcp.returncode}): {mcp.stdout!r} {mcp.stderr!r}"
    if mcp.returncode != 0 or name != "plumbscout":
        return False, f"'mcp' replied as {name!r} with code {mcp.returncode}"
    return True, f"'skill path' found {skill_file}; 'mcp' answered initialize."


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke test a built PlumbScout executable.")
    parser.add_argument("exe", type=Path, help="Path to PlumbScout.exe")
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="Seconds to wait for clean exit 0 (default: 60.0)",
    )
    args = parser.parse_args(argv)
    ok, message = smoke_test_executable(args.exe, timeout=args.timeout)
    if ok:
        agent_ok, agent_message = smoke_test_agent_commands([str(args.exe)], timeout=args.timeout)
        ok, message = agent_ok, f"{message}\n{agent_message}"
    stream = sys.stdout if ok else sys.stderr
    print(message, file=stream)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
