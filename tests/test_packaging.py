"""Packaging, app icon, exe smoke-test, and privacy-scrub verification tests."""

from __future__ import annotations

import importlib.util
import re
import struct
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_smoke_module():
    script_path = REPO_ROOT / "scripts" / "smoke_test_exe.py"
    spec = importlib.util.spec_from_file_location("smoke_test_exe", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_windows_app_icon_is_valid_multi_res_square_ico():
    ico_path = REPO_ROOT / "assets" / "plumbscout.ico"
    assert ico_path.is_file(), "Missing assets/plumbscout.ico"
    data = ico_path.read_bytes()
    assert len(data) > 64

    reserved, ico_type, count = struct.unpack_from("<HHH", data, 0)
    assert reserved == 0
    assert ico_type == 1  # ICON
    assert count >= 4

    sizes = []
    for i in range(count):
        w, h, _colors, _res, _planes, _bpp, size, offset = struct.unpack_from(
            "<BBBBHHII", data, 6 + i * 16
        )
        width = 256 if w == 0 else w
        height = 256 if h == 0 else h
        assert width == height
        assert offset + size <= len(data)
        frame = data[offset : offset + size]
        assert frame.startswith(b"\x89PNG\r\n\x1a\n")
        sizes.append(width)

    assert 32 in sizes
    assert 256 in sizes


def test_build_ps1_contains_required_standalone_flags():
    script = (REPO_ROOT / "build.ps1").read_text(encoding="utf-8")
    for required in (
        "plumbscout_app.py",
        "--noconfirm",
        "--windowed",
        "--name",
        "PlumbScout",
        "--icon",
        "assets/plumbscout.ico",
        "$SmokeTest",
        "scripts/smoke_test_exe.py",
    ):
        assert required in script, f"build.ps1 missing {required!r}"


def test_top_level_pyinstaller_launcher_loads_cleanly():
    launcher = REPO_ROOT / "plumbscout_app.py"
    assert launcher.is_file()
    spec = importlib.util.spec_from_file_location("plumbscout_app", launcher)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert callable(getattr(mod, "main", None))


def test_smoke_test_exe_passes_on_alive_process_and_fails_on_crash():
    smoke_mod = _load_smoke_module()
    ok, msg = smoke_mod.smoke_test_executable(
        Path(sys.executable),
        wait_seconds=0.4,
        extra_args=("-c", "import time; time.sleep(5)"),
    )
    assert ok is True, msg

    ok_fail, msg_fail = smoke_mod.smoke_test_executable(
        Path(sys.executable),
        wait_seconds=1.0,
        extra_args=("-c", "import sys; sys.stderr.write('boom'); sys.exit(2)"),
    )
    assert ok_fail is False
    assert "boom" in msg_fail or "code 2" in msg_fail


def test_release_docs_and_packaging_are_privacy_scrubbed():
    forbidden_patterns = [
        re.compile(r"[A-Za-z]:\\Users\\[^\\\s]+", re.IGNORECASE),
        re.compile(r"/Users/[^/\s]+"),
        re.compile(r"/home/[^/\s]+"),
        re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
        re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    ]
    files_to_check = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "CHANGELOG.md",
        REPO_ROOT / "RELEASE_CHECKLIST.md",
        REPO_ROOT / "build.ps1",
        REPO_ROOT / "pyproject.toml",
        REPO_ROOT / "LICENSE",
    ]
    for path in files_to_check:
        assert path.is_file(), f"Missing release file: {path.name}"
        text = path.read_text(encoding="utf-8")
        # Allow explicit documentation examples in RELEASE_CHECKLIST.md (`C:\Users\`)
        sanitized = text.replace("`C:\\Users\\`", "").replace("`/Users/`", "").replace("`/home/`", "")
        for pat in forbidden_patterns:
            match = pat.search(sanitized)
            assert match is None, f"Privacy leak in {path.name}: {match.group(0)}"
