"""install.ps1 adds the Start Menu shortcut on every install method (dry run, nothing installed)."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")

pytestmark = pytest.mark.skipif(os.name != "nt" or not POWERSHELL, reason="Windows PowerShell installer")


def _dry_run(tmp_path, method, *extra):
    fake = tmp_path / "bin"
    fake.mkdir()
    for tool in ("pipx", "uv"):   # found by Get-Command; never run in a dry run
        (fake / f"{tool}.cmd").write_text("@exit /b 1\n", encoding="ascii")
    env = {**os.environ, "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}",
           "PLUMBSCOUT_INSTALL_DRY_RUN": "1", "PLUMBSCOUT_METHOD": method}
    res = subprocess.run([POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                          str(ROOT / "install.ps1"), *extra],
                         capture_output=True, text=True, env=env, timeout=120)
    assert res.returncode == 0, res.stderr
    return res.stdout


@pytest.mark.parametrize("method", ["pipx", "uv"])
def test_tool_installs_add_the_start_menu_shortcut(tmp_path, method):
    out = _dry_run(tmp_path, method)
    line = next(ln for ln in out.splitlines() if "Start Menu shortcut" in ln)
    assert "PlumbScout.lnk" in line and line.endswith("plumbscout-gui.exe")


def test_no_shortcut_skips_it(tmp_path):
    assert "Start Menu shortcut" not in _dry_run(tmp_path, "uv", "-NoShortcut")


def test_icon_ships_in_the_package():
    assert (ROOT / "plumbscout" / "assets" / "plumbscout.ico").is_file()
    assert '"assets/*.ico"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
