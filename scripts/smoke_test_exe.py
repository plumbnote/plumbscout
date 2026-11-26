"""Offscreen startup smoke test for the packaged PlumbScout executable."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Sequence


def smoke_test_executable(
    exe_path: Path,
    *,
    wait_seconds: float = 3.0,
    extra_args: Sequence[str] = (),
) -> tuple[bool, str]:
    """Launch exe_path under QT_QPA_PLATFORM=offscreen and verify it stays alive."""
    target = Path(exe_path)
    if not target.is_file():
        return False, f"Executable not found: {target}"

    env = os.environ.copy()
    env.setdefault("QT_QPA_PLATFORM", "offscreen")

    proc = subprocess.Popen(
        [str(target), *extra_args],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + max(0.2, float(wait_seconds))
        while time.monotonic() < deadline:
            rc = proc.poll()
            if rc is not None:
                stdout, stderr = proc.communicate(timeout=5)
                err_text = stderr.decode("utf-8", errors="replace").strip()
                out_text = stdout.decode("utf-8", errors="replace").strip()
                detail = err_text or out_text or f"exited early with code {rc}"
                return False, f"Executable crashed on launch (code {rc}): {detail}"
            time.sleep(0.1)
        return True, f"Executable stayed alive for {wait_seconds:.1f}s under offscreen Qt."
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke test a built PlumbScout executable.")
    parser.add_argument("exe", type=Path, help="Path to PlumbScout.exe")
    parser.add_argument(
        "--wait-seconds",
        type=float,
        default=3.0,
        help="Seconds to confirm process stays running cleanly (default: 3.0)",
    )
    args = parser.parse_args(argv)
    ok, message = smoke_test_executable(args.exe, wait_seconds=args.wait_seconds)
    stream = sys.stdout if ok else sys.stderr
    print(message, file=stream)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
