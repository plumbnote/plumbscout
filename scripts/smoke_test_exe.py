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
    stream = sys.stdout if ok else sys.stderr
    print(message, file=stream)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
