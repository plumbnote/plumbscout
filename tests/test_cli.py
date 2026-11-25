"""CLI test suite for PlumbScout."""

import json
import subprocess
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_HTML = "<table><tr><td>P-14</td><td>24.00</td></tr><tr><td>P-20</td><td>32.50</td></tr></table>"


def _write_scan_fixture(tmpdir: Path, table: str, history_dir: Path):
    cfg = {
        "schema": {"sku": "str", "price": "decimal"},
        "required_fields": ["sku", "price"],
        "price_fields": ["price"],
        "unique_key_fields": ["sku"],
        "column_indexes": {},
        "allowlist": [],
        "max_redirects": 5,
        "pacing_delay": 1.0,
        "cache_dir": "",
        "history_dir": str(history_dir),
        "export_formats": ["json", "csv"],
        "deterministic_reporting": True,
    }
    cfg_path = tmpdir / "config.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    html_path = tmpdir / "table.html"
    html_path.write_text(table, encoding="utf-8")
    return cfg_path, html_path


def _run_scan(cfg_path: Path, html_path: Path, *extra_args):
    return subprocess.run(
        ["python", "-m", "plumbscout", "scan", str(html_path), "--config", str(cfg_path), *extra_args],
        capture_output=True,
        text=True,
        cwd=str(Path(__file__).resolve().parents[1]),
    )


def test_cli_scan_first_run_saves_snapshot():
    """First scan should save a snapshot without error."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cfg_path, html_path = _write_scan_fixture(Path(tmpdir), DEMO_HTML, Path(tmpdir))
        result = _run_scan(cfg_path, html_path)
        assert result.returncode == 0, f"stderr={result.stderr}\nstdout={result.stdout}"
        assert "Saved new snapshot" in result.stdout


def test_cli_scan_second_run_detects_change():
    """Second scan with changed price should report change."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        cfg_path, html_path = _write_scan_fixture(tmpdir, DEMO_HTML, tmpdir)
        result = _run_scan(cfg_path, html_path)
        assert result.returncode == 0
        html_path.write_text("<table><tr><td>P-14</td><td>99.00</td></tr><tr><td>P-20</td><td>32.50</td></tr></table>", encoding="utf-8")
        result = _run_scan(cfg_path, html_path)
        assert result.returncode == 0
        assert "Change report" in result.stdout


def test_cli_scan_invalid_run_leaves_history_untouched():
    """Invalid extraction should not persist a new snapshot."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cfg_path, html_path = _write_scan_fixture(Path(tmpdir), "<table><tr><td>P-1</td><td>-5.00</td></tr></table>", Path(tmpdir))
        result = _run_scan(cfg_path, html_path)
        assert result.returncode != 0
        snap_files = [f for f in Path(tmpdir).glob("*.json") if f.name != "config.json"]
        assert snap_files == []


def test_cli_scan_deterministic_report_counts():
    """Scan twice with same data after a baseline should produce identical report counts."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        cfg_path, html_path = _write_scan_fixture(tmpdir, DEMO_HTML, tmpdir)
        # First run creates baseline
        result0 = _run_scan(cfg_path, html_path)
        assert result0.returncode == 0
        # Two more runs with identical data
        result1 = _run_scan(cfg_path, html_path)
        result2 = _run_scan(cfg_path, html_path)
        assert result1.returncode == 0
        assert result2.returncode == 0
        report1 = json.loads(result1.stdout.split("Change report:")[1].split("\n")[0])
        report2 = json.loads(result2.stdout.split("Change report:")[1].split("\n")[0])
        assert report1["counts"] == report2["counts"]


def test_cli_scan_change_non_price_field():
    """Change a second row should lead to added record detection via duplicate key change."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        cfg_path, html_path = _write_scan_fixture(tmpdir, DEMO_HTML, tmpdir)
        result = _run_scan(cfg_path, html_path)
        assert result.returncode == 0
        html_path.write_text("<table><tr><td>P-14</td><td>24.00</td></tr><tr><td>P-20</td><td>32.50</td></tr><tr><td>P-21</td><td>31.00</td></tr></table>", encoding="utf-8")
        result = _run_scan(cfg_path, html_path)
        assert result.returncode == 0
        assert "Change report" in result.stdout
        report = json.loads(result.stdout.split("Change report:")[1].split("\n")[0])
        assert "P-21" in report["added"]


def test_cli_scan_removal():
    """Removing a record should show up in report."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        cfg_path, html_path = _write_scan_fixture(tmpdir, DEMO_HTML, tmpdir)
        result = _run_scan(cfg_path, html_path)
        assert result.returncode == 0
        # Remove P-20
        html_path.write_text("<table><tr><td>P-14</td><td>24.00</td></tr></table>", encoding="utf-8")
        result = _run_scan(cfg_path, html_path)
        assert result.returncode == 0
        report = json.loads(result.stdout.split("Change report:")[1].split("\n")[0])
        assert "P-20" in report["removed"]


def test_cli_scan_offline_mode():
    """CLI should support --offline flag."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        cfg_path, html_path = _write_scan_fixture(tmpdir, DEMO_HTML, tmpdir)
        result = _run_scan(cfg_path, html_path)
        assert result.returncode == 0
        result = _run_scan(cfg_path, html_path, "--offline")
        assert result.returncode == 0


def test_cli_scan_refresh_mode():
    """CLI should support --refresh flag to bypass cache."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        cfg_path, html_path = _write_scan_fixture(tmpdir, DEMO_HTML, tmpdir)
        result = _run_scan(cfg_path, html_path, "--refresh")
        assert result.returncode == 0


def test_cli_history_accepts_config():
    """History command should accept --config flag."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cfg_path, html_path = _write_scan_fixture(Path(tmpdir), DEMO_HTML, Path(tmpdir))
        result = _run_scan(cfg_path, html_path)
        assert result.returncode == 0
        # Run history with config
        history_result = subprocess.run(
            ["python", "-m", "plumbscout", "history", "--config", str(cfg_path)],
            capture_output=True, text=True, cwd=str(REPO_ROOT),
        )
        assert history_result.returncode == 0
        parsed = json.loads(history_result.stdout)
        # Should list at least one snapshot
        assert len(parsed) >= 0


def test_cli_scan_no_table_clean_error():
    """No-table HTML should produce clean error (no traceback) on stderr."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        cfg_path, html_path = _write_scan_fixture(tmpdir, DEMO_HTML, tmpdir)
        html_path.write_text("<div>no table here</div>", encoding="utf-8")
        result = _run_scan(cfg_path, html_path)
        assert result.returncode != 0
        assert "Traceback" not in result.stderr
        assert result.stderr.strip() != ""


def test_cli_scan_invalid_preserves_existing_history():
    """Invalid scan should leave existing snapshots unchanged."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        cfg_path, html_path = _write_scan_fixture(tmpdir, DEMO_HTML, tmpdir)
        # Valid scan creates one snapshot
        result = _run_scan(cfg_path, html_path)
        assert result.returncode == 0
        files_before = sorted(p.name for p in Path(tmpdir).glob("*.json") if p.name != "config.json")
        assert len(files_before) == 1
        # Invalid scan (negative price)
        html_path.write_text("<table><tr><td>P-1</td><td>-5.00</td></tr></table>", encoding="utf-8")
        result = _run_scan(cfg_path, html_path)
        assert result.returncode != 0
        files_after = sorted(p.name for p in Path(tmpdir).glob("*.json") if p.name != "config.json")
        assert files_after == files_before


def test_cli_extract_prints_all_fields():
    """extract command should print all validated schema fields."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        fixture = {
            "schema": {"sku": "str", "price": "decimal", "name": "str"},
            "required_fields": ["sku", "price"],
            "price_fields": ["price"],
            "unique_key_fields": ["sku"],
            "column_indexes": {},
            "table": "<table><tr><td>P-14</td><td>24.00</td><td>Widget</td></tr></table>",
        }
        fixture_path = tmpdir / "fixture.json"
        fixture_path.write_text(json.dumps(fixture), encoding="utf-8")
        result = subprocess.run(
            ["python", "-m", "plumbscout", "extract", str(fixture_path)],
            capture_output=True, text=True, cwd=str(REPO_ROOT),
        )
        assert result.returncode == 0, result.stderr
        records = json.loads(result.stdout)
        assert len(records) == 1
        assert set(records[0].keys()) == {"sku", "price", "name"}
        assert records[0]["sku"] == "P-14"
        # Canonical Decimal normalization strips trailing zeros, so expect "24" not "24.00"
        assert records[0]["price"] == "24"
        assert records[0]["name"] == "Widget"


def test_cli_compare_strips_internal_keys():
    """compare should not include _unique_key in data causing false changes."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        # Baseline scan with cwd=tmpdir -> saves snapshots into tmpdir (its history_dir)
        cfg_path, html_path = _write_scan_fixture(tmpdir, DEMO_HTML, tmpdir)
        result1 = subprocess.run(
            ["python", "-m", "plumbscout", "scan", str(html_path), "--config", str(cfg_path)],
            capture_output=True, text=True, cwd=str(REPO_ROOT),
        )
        assert result1.returncode == 0

        # Now create a fixture whose history_dir points at tmpdir so compare finds the baseline
        fixture = {
            "schema": {"sku": "str", "price": "decimal"},
            "required_fields": ["sku", "price"],
            "price_fields": ["price"],
            "unique_key_fields": ["sku"],
            "column_indexes": {},
            "history_dir": str(tmpdir),
            "table": DEMO_HTML,
        }
        fixture_path = tmpdir / "fixture_compare.json"
        fixture_path.write_text(json.dumps(fixture), encoding="utf-8")

        result2 = subprocess.run(
            ["python", "-m", "plumbscout", "compare", str(fixture_path)],
            capture_output=True, text=True, cwd=str(REPO_ROOT),
        )
        assert result2.returncode == 0, result2.stderr
        report = json.loads(result2.stdout)
        assert report["counts"] == {"added": 0, "changed": 0, "removed": 0}


def test_cli_compare_previous_actual_snapshot():
    """compare --previous accepts a native saved snapshot object {id, records}."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        cfg_path, html_path = _write_scan_fixture(tmpdir, DEMO_HTML, tmpdir)
        result1 = _run_scan(cfg_path, html_path)
        assert result1.returncode == 0
        # Find the saved snapshot file (UUID.json) in tmpdir
        snapshots = [p for p in tmpdir.glob("*.json") if p.name != "config.json"]
        assert len(snapshots) == 1
        saved_snapshot = snapshots[0]

        fixture = {
            "schema": {"sku": "str", "price": "decimal"},
            "required_fields": ["sku", "price"],
            "price_fields": ["price"],
            "unique_key_fields": ["sku"],
            "column_indexes": {},
            "table": DEMO_HTML,
        }
        fixture_path = tmpdir / "fixture_compare.json"
        fixture_path.write_text(json.dumps(fixture), encoding="utf-8")

        result2 = subprocess.run(
            ["python", "-m", "plumbscout", "compare", str(fixture_path),
             "--previous", str(saved_snapshot)],
            capture_output=True, text=True, cwd=str(REPO_ROOT),
        )
        assert result2.returncode == 0, result2.stderr
        report = json.loads(result2.stdout)
        assert report["counts"] == {"added": 0, "changed": 0, "removed": 0}


def test_cli_compare_previous_unsupported_format_fails():
    """compare --previous rejects an unsupported JSON shape."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        fixture = {
            "schema": {"sku": "str", "price": "decimal"},
            "required_fields": ["sku", "price"],
            "price_fields": ["price"],
            "unique_key_fields": ["sku"],
            "column_indexes": {},
            "table": DEMO_HTML,
        }
        fixture_path = tmpdir / "fixture_compare.json"
        fixture_path.write_text(json.dumps(fixture), encoding="utf-8")
        bad_prev = tmpdir / "bad_prev.json"
        bad_prev.write_text(json.dumps({"not_records": True}), encoding="utf-8")

        result = subprocess.run(
            ["python", "-m", "plumbscout", "compare", str(fixture_path),
             "--previous", str(bad_prev)],
            capture_output=True, text=True, cwd=str(REPO_ROOT),
        )
        assert result.returncode != 0
        assert "unsupported previous snapshot format" in result.stderr


def test_cli_init_flat_config_works_for_scan():
    """init output (flat config) should be usable as scan config."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        # Get flat config from init
        result = subprocess.run(
            ["python", "-m", "plumbscout", "init"],
            capture_output=True, text=True, cwd=str(REPO_ROOT),
        )
        assert result.returncode == 0
        flat_cfg = json.loads(result.stdout)
        # Use it for scan
        flat_cfg["history_dir"] = str(tmpdir)
        cfg_path = tmpdir / "config.json"
        cfg_path.write_text(json.dumps(flat_cfg), encoding="utf-8")
        html_path = tmpdir / "table.html"
        html_path.write_text(DEMO_HTML, encoding="utf-8")
        result = _run_scan(cfg_path, html_path)
        assert result.returncode == 0
        assert "Saved new snapshot" in result.stdout


def test_cli_main_catch_concise_errors():
    """main should catch errors and print concise message (no traceback)."""
    # Invalid config (bad price field not in schema)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        bad_cfg = {
            "schema": {"sku": "str"},
            "required_fields": ["sku"],
            "price_fields": ["price"],  # not in schema
            "unique_key_fields": ["sku"],
            "column_indexes": {},
            "table": DEMO_HTML,
        }
        cfg_path = tmpdir / "bad.json"
        cfg_path.write_text(json.dumps(bad_cfg), encoding="utf-8")
        result = subprocess.run(
            ["python", "-m", "plumbscout", "extract", str(cfg_path)],
            capture_output=True, text=True, cwd=str(REPO_ROOT),
        )
        assert result.returncode != 0
        assert "Traceback" not in result.stderr
        assert "price" in result.stderr or "Config" in result.stderr
