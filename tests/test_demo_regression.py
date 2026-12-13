"""demo/run.py must run the real engine end to end from a source checkout."""

import subprocess
import sys
from pathlib import Path


def test_demo_script_runs_the_real_demo(tmp_path):
    result = subprocess.run(
        [sys.executable, "demo/run.py", "--out", str(tmp_path / "out")],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[1],
    )
    assert result.returncode == 0, f"stderr: {result.stderr}"
    assert "VALVE-15  price 14.90 -> 16.90 (+2.00, +13.42%)" in result.stdout
    assert "History untouched (2 snapshots)" in result.stdout
    assert (tmp_path / "out" / "report.html").is_file()
    assert "plumbscout scan your-price-list.html --config scout.json" in result.stdout, "says what to do next"
