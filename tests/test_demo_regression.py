"""Demo regression test: verifies demo/run.py output via subprocess."""

import subprocess
from pathlib import Path


def test_demo_run_output_exact():
    """demo/run.py must produce the documented terminal output exactly."""
    expected = (
        "P-14: 24.00 EUR\n"
        "  Changed: 26.00 -> 24.00 EUR\n"
        "P-20: 32.50 EUR\n"
    )
    result = subprocess.run(
        ["python", "demo/run.py"],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[1],
    )
    assert result.returncode == 0, f"stderr: {result.stderr}"
    assert result.stdout == expected, f"stdout={result.stdout!r}"
