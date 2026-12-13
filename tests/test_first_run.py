"""The README top and the installers lead a new user straight to a working first command."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_readme_opens_with_install_first_run_and_next_steps():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## (.+)$", text, re.M)
    assert headings[:4] == ["Install", "First run", "Use it from Claude, Cursor, VS Code or your terminal agent",
                            "Next steps"]
    install = text.split("## Install\n", 1)[1].split("## First run", 1)[0]
    commands = re.findall(r"```\w*\n(.+?)\n```", install)
    assert commands == [
        "irm https://raw.githubusercontent.com/plumbnote/plumbscout/main/install.ps1 | iex",
        "curl -fsSL https://raw.githubusercontent.com/plumbnote/plumbscout/main/install.sh | sh",
        'pipx install "plumbscout @ https://github.com/plumbnote/plumbscout/archive/v1.2.0.tar.gz"',
    ]
    first_run = text.split("## First run\n", 1)[1].split("## Use it from", 1)[0]
    assert re.findall(r"```sh\n(.+?)\n```", first_run) == ["plumbscout demo"]


@pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX sh")
def test_install_sh_dry_run_points_at_the_demo(tmp_path):
    env = {**os.environ, "PLUMBSCOUT_INSTALL_DRY_RUN": "1", "PLUMBSCOUT_METHOD": "venv",
           "PLUMBSCOUT_PYTHON": sys.executable, "PLUMBSCOUT_INSTALL_DIR": str(tmp_path / "app"),
           "PLUMBSCOUT_BIN_DIR": str(tmp_path / "bin")}
    result = subprocess.run(["sh", str(ROOT / "install.sh")], env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert "First run: plumbscout demo" in result.stdout
    assert not (tmp_path / "app").exists(), "a dry run changes nothing"


def test_install_ps1_points_at_the_demo():
    assert "First run: plumbscout demo" in (ROOT / "install.ps1").read_text(encoding="utf-8")
