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


def test_smoke_test_exe_passes_on_clean_exit_and_fails_on_crash_or_timeout(tmp_path: Path):
    smoke_mod = _load_smoke_module()

    # 1. Clean exit 0 -> PASS
    ok, msg = smoke_mod.smoke_test_executable(
        Path(sys.executable),
        timeout=5.0,
        extra_args=("-c", "import sys; sys.exit(0)"),
    )
    assert ok is True, msg

    # 2. Non-zero crash -> FAIL
    ok_fail, msg_fail = smoke_mod.smoke_test_executable(
        Path(sys.executable),
        timeout=5.0,
        extra_args=("-c", "import sys; sys.stderr.write('boom'); sys.exit(2)"),
    )
    assert ok_fail is False
    assert "boom" in msg_fail or "code 2" in msg_fail

    # 3. Never signals ready (timeout) -> FAIL and kills spawned child process tree
    child_pid_file = tmp_path / "child.pid"
    parent_script = (
        "import subprocess, sys, time; "
        f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
        f"open({str(child_pid_file)!r}, 'w').write(str(p.pid)); "
        "time.sleep(60)"
    )
    ok_timeout, msg_timeout = smoke_mod.smoke_test_executable(
        Path(sys.executable),
        timeout=5,  # long enough for a loaded runner to spawn the child and write its PID
        extra_args=("-c", parent_script),
    )
    assert ok_timeout is False
    assert "timed out" in msg_timeout.lower()
    assert child_pid_file.is_file(), "child never started, so the process-tree kill was not exercised"
    child_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
    # Verify child process was terminated (no child left behind)
    if sys.platform == "win32":
        import subprocess as sp
        res = sp.run(
            ["tasklist", "/FI", f"PID eq {child_pid}", "/NH"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert str(child_pid) not in res.stdout
    else:
        import os
        try:
            os.kill(child_pid, 0)
            raise AssertionError(f"Child PID {child_pid} still alive after timeout kill")
        except ProcessLookupError:
            pass


def test_gui_smoke_test_flag_exits_zero_cleanly():
    import os
    import subprocess

    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    res = subprocess.run(
        [sys.executable, "-m", "plumbscout.gui", "--smoke-test"],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        cwd=str(REPO_ROOT),
    )
    assert res.returncode == 0, f"stderr={res.stderr}\nstdout={res.stdout}"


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
        REPO_ROOT / "CONTRIBUTING.md",
        REPO_ROOT / "SECURITY.md",
        REPO_ROOT / "install.ps1",
        REPO_ROOT / "install.sh",
        REPO_ROOT / "examples" / "github-action" / "price-watch.yml",
    ]
    for path in files_to_check:
        assert path.is_file(), f"Missing release file: {path.name}"
        text = path.read_text(encoding="utf-8")
        # Allow explicit documentation examples in RELEASE_CHECKLIST.md (`C:\Users\`)
        sanitized = text.replace("`C:\\Users\\`", "").replace("`/Users/`", "").replace("`/home/`", "")
        for pat in forbidden_patterns:
            match = pat.search(sanitized)
            assert match is None, f"Privacy leak in {path.name}: {match.group(0)}"


def test_agent_command_smoke_check_passes_on_the_source_tree(monkeypatch):
    """The same check CI runs on the built exe: `skill path` and an MCP `initialize` handshake."""
    monkeypatch.setenv("PYTHONPATH", str(REPO_ROOT))
    ok, msg = _load_smoke_module().smoke_test_agent_commands([sys.executable, "-m", "plumbscout"], timeout=60)
    assert ok, msg


def test_launcher_routes_agent_commands_to_the_cli(monkeypatch):
    spec = importlib.util.spec_from_file_location("plumbscout_app", REPO_ROOT / "plumbscout_app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    calls = []
    monkeypatch.setattr("plumbscout.cli.main", lambda argv: calls.append(argv) or 0)
    assert mod.main(["skill", "path"]) == 0
    assert calls == [["skill", "path"]]


def test_pyinstaller_bundle_includes_the_skill_file():
    assert "plumbscout/skill/SKILL.md;plumbscout/skill" in (REPO_ROOT / "build.ps1").read_text(encoding="utf-8")


def test_frozen_exe_registers_itself_without_python_module_args(monkeypatch):
    from plumbscout import mcp

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\PlumbScout.exe")
    assert mcp.server_entry() == {"command": r"C:\Apps\PlumbScout.exe", "args": ["mcp"]}
    assert mcp.instructions("codex") == r"codex mcp add plumbscout -- C:\Apps\PlumbScout.exe mcp"


def test_one_file_exe_says_its_skill_path_is_temporary(monkeypatch, capsys):
    from plumbscout import mcp

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\PlumbScout.exe")
    assert mcp.cmd_skill("path") == 0
    out, err = capsys.readouterr()
    assert out.strip() == str(mcp.SKILL_FILE) and "skill install" in err
