"""Test suite for PlumbScout – extraction, retrieval, snapshot, comparison behaviours."""

import tempfile
from decimal import Decimal
from pathlib import Path

import pytest

from plumbscout.config import ExtractionConfig, SnapshotConfig, RetrievalConfig, ConfigValidationError
from plumbscout.extraction import Extractor, ValidationError, parse_fixture
from plumbscout.retrieval import Retriever, RetrievalError
from plumbscout.diff_service import compute_detailed_diff as compare_records
from plumbscout.snapshot import SnapshotHistory, _canonical


REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_HTML = "<table><tr><td>P-14</td><td>24.00</td></tr><tr><td>P-20</td><td>32.50</td></tr></table>"


def _make_extractor(schema=None, required=None, price_fields=None, key_fields=None, column_indexes=None):
    cfg = ExtractionConfig(
        schema=schema or {"sku": "str", "price": "decimal"},
        required_fields=set(required) if required is not None else set(["sku", "price"]),
        price_fields=set(price_fields) if price_fields is not None else set(["price"]),
        unique_key_fields=set(key_fields) if key_fields is not None else set(["sku"]),
        column_indexes=column_indexes or {},
    )
    return Extractor(cfg)


# ------------------------------------------------------------------
# Extraction tests
# ------------------------------------------------------------------


def test_extraction_demo_two_records():
    """Demo fixture produces two records."""
    records = parse_fixture(
        DEMO_HTML,
        schema={"sku": "str", "price": "decimal"},
        required=["sku", "price"],
        price_fields=["price"],
        unique_key_fields=["sku"],
    )
    assert len(records) == 2
    assert records[0]["sku"] == "P-14"
    assert Decimal(str(records[0]["price"])) == Decimal("24.00")


def test_extraction_accepts_zero_price():
    """Required numeric zero must be valid."""
    extractor = _make_extractor()
    records = extractor.extract_table("<table><tr><td>P-1</td><td>0.00</td></tr></table>")
    assert len(records) == 1
    assert Decimal(str(records[0]["price"])) == Decimal("0.00")


def test_extraction_rejects_negative_price():
    """Negative price must be rejected during validation."""
    extractor = _make_extractor()
    with pytest.raises(ValidationError):
        extractor.extract_table("<table><tr><td>P-1</td><td>-5.00</td></tr></table>")


def test_extraction_rejects_duplicate_unique_keys():
    """Duplicate unique keys must be rejected."""
    extractor = _make_extractor()
    with pytest.raises(ValidationError):
        extractor.extract_table(
            "<table><tr><td>P-1</td><td>10.00</td></tr><tr><td>P-1</td><td>11.00</td></tr></table>"
        )


def test_extraction_config_validation_error_on_unknown_type():
    """Unknown field type must fail during configuration validation."""
    with pytest.raises(ConfigValidationError):
        _make_extractor(schema={"sku": "str", "price": "unknown"})


# ------------------------------------------------------------------
# Retrieval tests (unit, no network)
# ------------------------------------------------------------------


def test_retriever_fetch_denies_empty_allowlist():
    """Empty allowlist denies network access by default."""
    retriever = Retriever(RetrievalConfig(allowlist=set(), cache_dir=None))
    with pytest.raises(RetrievalError):
        retriever.fetch("https://example.com/anything")


def test_retriever_fetch_denies_disallowed_domain():
    """Disallowed domain must be rejected before any network contact."""
    retriever = Retriever(RetrievalConfig(allowlist={"allowed.example.com"}, cache_dir=None))
    with pytest.raises(RetrievalError):
        retriever.fetch("https://evil.example.com/anything")


def test_retriever_fetch_supports_offline_cache_hit():
    """Offline mode must use cached content when present."""
    with tempfile.TemporaryDirectory() as tmpdir:
        retriever = Retriever(RetrievalConfig(allowlist={"allowed.example.com"}, cache_dir=Path(tmpdir)))
        cache_key = retriever._cache_key("https://allowed.example.com/page")
        retriever._write_cache(
            cache_key,
            {"content": "<table><tr><td>P-1</td><td>5.00</td></tr></table>", "url": "https://allowed.example.com/page"},
        )
        html = retriever.fetch("https://allowed.example.com/page", offline=True)
        assert "P-1" in html


def test_retriever_fetch_offline_missing_cache_raises():
    """Offline mode must raise when cache is empty."""
    with tempfile.TemporaryDirectory() as tmpdir:
        retriever = Retriever(RetrievalConfig(allowlist={"allowed.example.com"}, cache_dir=Path(tmpdir)))
        with pytest.raises(RetrievalError):
            retriever.fetch("https://allowed.example.com/missing", offline=True)


# ------------------------------------------------------------------
# Snapshot / comparison tests
# ------------------------------------------------------------------


def test_snapshot_save_load_latest_compare():
    """Snapshot save/load/compare behaviours work."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cfg = SnapshotConfig(history_dir=Path(tmpdir))
        history = SnapshotHistory(cfg)
        history.save_snapshot([
            {"unique_key": "P-1", "data": {"sku": "P-1", "price": Decimal("10.00")}},
        ])
        latest1 = history.latest_snapshot()
        assert latest1 is not None
        assert len(latest1.get("records", [])) == 1

        snap_id_2 = history.save_snapshot([
            {"unique_key": "P-1", "data": {"sku": "P-1", "price": Decimal("12.00")}},
        ])
        latest2 = history.latest_snapshot()
        assert latest2 is not None
        assert latest2.get("id") == snap_id_2

        report = compare_records(latest2.get("records", []), latest1.get("records", []))
        assert "P-1" in report["changed"]
        assert report["counts"]["changed"] == 1


def test_compare_records_decimal_canonicalization():
    """compare_records uses _canonical so Decimal('10.0') == Decimal('10.00')."""
    current = [
        {"unique_key": "P-1", "data": {"sku": "P-1", "price": Decimal("10.0")}},
        {"unique_key": "P-2", "data": {"sku": "P-2", "price": Decimal("20.00")}},
    ]
    previous = [
        {"unique_key": "P-1", "data": {"sku": "P-1", "price": Decimal("10.00")}},
        {"unique_key": "P-3", "data": {"sku": "P-3", "price": Decimal("5.0")}},
    ]
    report = compare_records(current, previous)
    assert "P-1" not in report["changed"]
    assert "P-2" in report["added"]
    assert "P-3" in report["removed"]


def test_compare_records_detects_full_field_change():
    """Changed non-price field should be detected (all fields compared)."""
    current = [
        {"unique_key": "P-1", "data": {"sku": "P-1", "price": Decimal("10.00")}},
    ]
    previous = [
        {"unique_key": "P-1", "data": {"sku": "P-2", "price": Decimal("10.00")}},
    ]
    report = compare_records(current, previous)
    assert "P-1" in report["changed"]


def test_canonical_decimal_normalizes():
    assert _canonical(Decimal("10.00")) == _canonical(Decimal("10.0"))
    assert _canonical(Decimal("0")) == _canonical(Decimal("0.00"))
    assert _canonical(Decimal("0")) != _canonical(Decimal("1.0"))


def test_save_snapshot_uses_uuid_filename_not_user_key():
    """save_snapshot writes files under UUID names; user keys never become filenames."""
    with tempfile.TemporaryDirectory() as tmpdir:
        cfg = SnapshotConfig(history_dir=Path(tmpdir))
        history = SnapshotHistory(cfg)
        snap_id = history.save_snapshot([
            {"unique_key": "../../evil", "data": {"sku": "X", "price": Decimal("1.00")}},
        ])
        assert snap_id and isinstance(snap_id, str)
        files = list(Path(tmpdir).glob("*.json"))
        assert len(files) == 1
        assert files[0].name != "../../evil"
        assert "evil" not in files[0].name


# ------------------------------------------------------------------
# Redirect handler unit tests (no network)
# ------------------------------------------------------------------


def _stub_retriever():
    """Minimal retriever stub with just _pace_before_request."""
    from plumbscout.config import RetrievalConfig
    r = Retriever(RetrievalConfig(allowlist={"allowed.com"}, cache_dir=None))
    return r


def test_redirect_handler_precontact_disallowed_domain():
    """Redirect to disallowed domain must raise before any network contact."""
    from urllib.request import Request
    from plumbscout.retrieval import _ValidatingRedirectHandler
    h = _ValidatingRedirectHandler({"allowed.com"}, 5, _stub_retriever())
    req = Request("https://allowed.com/start")
    assert h._redirect_count == 0
    with pytest.raises(RetrievalError):
        h.redirect_request(req, None, 302, "", {}, "https://evil.com/target")
    # Count not incremented because validation raised before increment
    assert h._redirect_count == 0


def test_redirect_handler_relative_url_rejected():
    """Relative redirect (no host) must be rejected before contact."""
    from urllib.request import Request
    from plumbscout.retrieval import _ValidatingRedirectHandler
    h = _ValidatingRedirectHandler({"allowed.com"}, 5, _stub_retriever())
    req = Request("https://allowed.com/start")
    with pytest.raises(RetrievalError):
        h.redirect_request(req, None, 302, "", {}, "/relative/path")
    assert h._redirect_count == 0


def test_redirect_handler_unsupported_scheme_rejected():
    """Redirect to ftp:// must be rejected before contact."""
    from urllib.request import Request
    from plumbscout.retrieval import _ValidatingRedirectHandler
    h = _ValidatingRedirectHandler({"allowed.com"}, 5, _stub_retriever())
    req = Request("https://allowed.com/start")
    with pytest.raises(RetrievalError):
        h.redirect_request(req, None, 302, "", {}, "ftp://allowed.com/x")
    assert h._redirect_count == 0


def test_redirect_handler_counts_and_enforces_max():
    """Redirect handler must count hops and enforce max."""
    from urllib.request import Request
    from plumbscout.retrieval import _ValidatingRedirectHandler
    h = _ValidatingRedirectHandler({"allowed.com"}, 2, _stub_retriever())
    req = Request("https://allowed.com/start")
    req2 = h.redirect_request(req, None, 302, "", {}, "https://allowed.com/a")
    assert h._redirect_count == 1
    assert req2 is not None
    req3 = h.redirect_request(req2, None, 302, "", {}, "https://allowed.com/b")
    assert h._redirect_count == 2
    # Third hop exceeds max
    with pytest.raises(RetrievalError):
        h.redirect_request(req3, None, 302, "", {}, "https://allowed.com/c")
    assert h._redirect_count == 3


# ------------------------------------------------------------------
# Fetch-level redirect reset + pacing
# ------------------------------------------------------------------


def test_fetch_resets_redirect_count_each_fetch():
    """fetch must reset redirect count per call (hop reset)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        retriever = Retriever(RetrievalConfig(allowlist={"a.com"}, cache_dir=Path(tmpdir)))
        key = retriever._cache_key("https://a.com/x")
        retriever._write_cache(key, {"content": "<html></html>"})
        # Simulate a leftover redirect count from a prior failed fetch
        retriever._redirect_handler._redirect_count = 3
        retriever.fetch("https://a.com/x", offline=True)
        assert retriever._redirect_handler._redirect_count == 0


def test_pacing_recorded_even_on_failure(monkeypatch):
    """Pacing timestamp must be recorded even when the network request fails."""
    from urllib.error import URLError
    retriever = Retriever(RetrievalConfig(allowlist={"a.com"}, pacing_delay=0.01, cache_dir=None))

    def boom(req, timeout=None):
        raise URLError("no network")

    monkeypatch.setattr(retriever._opener, "open", boom)
    with pytest.raises(RetrievalError):
        retriever.fetch("https://a.com/x")
    # Timestamp was set before the request attempt, even though it failed
    assert retriever._last_request_time > 0


# ------------------------------------------------------------------
# Extraction API unit tests
# ------------------------------------------------------------------


def test_extraction_no_table_raises_clean():
    """No table must raise a clean ValidationError (not return empty)."""
    extractor = _make_extractor()
    with pytest.raises(ValidationError):
        extractor.extract_table("<div>no table</div>")


def test_extraction_column_index_out_of_range_raises():
    """Configured column index beyond row cells must raise (out-of-range fail)."""
    extractor = _make_extractor(column_indexes={"sku": 9})
    with pytest.raises(ValidationError):
        extractor.extract_table("<table><tr><td>P-1</td><td>10.00</td></tr></table>")


def test_extraction_negative_value_non_price_field_ok():
    """Negative values on non-price numeric fields are allowed."""
    # Use a non-price numeric field ("qty") that is not in price_fields
    extractor = _make_extractor(
        schema={"sku": "str", "qty": "decimal"},
        required=["sku", "qty"],
        price_fields=set(),
        key_fields=["sku"],
    )
    records = extractor.extract_table("<table><tr><td>P-1</td><td>-5.00</td></tr></table>")
    assert len(records) == 1
    assert records[0]["sku"] == "P-1"


def test_extraction_negative_price_price_field_rejects():
    """Negative price field must be rejected."""
    extractor = _make_extractor(schema={"sku": "str", "price": "decimal"}, price_fields={"price"})
    with pytest.raises(ValidationError):
        extractor.extract_table("<table><tr><td>P-1</td><td>-5.00</td></tr></table>")


def test_extraction_unique_key_parts_must_be_nonempty():
    """Every key part must be nonempty even for composite keys."""
    extractor = _make_extractor(key_fields={"sku", "price"})
    with pytest.raises(ValidationError):
        extractor.extract_table("<table><tr><td></td><td>10.00</td></tr></table>")


def test_latest_snapshot_ignores_clock_ties_and_mtime(tmp_path, monkeypatch):
    """Back-to-back saves in one clock tick, or a git checkout that resets mtimes,
    must still resolve "latest" to the last snapshot saved."""
    import os
    from datetime import datetime as real_datetime

    import plumbscout.snapshot as snapshot_module

    class FrozenDatetime(real_datetime):
        @classmethod
        def utcnow(cls):
            return real_datetime(2026, 1, 1, 12, 0, 0)

    monkeypatch.setattr(snapshot_module, "datetime", FrozenDatetime)
    history = SnapshotHistory(SnapshotConfig(history_dir=tmp_path))
    ids = [history.save_snapshot([{"unique_key": "P-1", "data": {"price": str(n)}}]) for n in range(3)]

    # Oldest snapshot gets the newest mtime, as a fresh checkout can do.
    for age, snap_id in enumerate(ids):
        os.utime(tmp_path / f"{snap_id}.json", (1_000_000 - age, 1_000_000 - age))

    assert history.latest_snapshot()["id"] == ids[-1]
    assert [s["id"] for s in history.list_snapshots()] == ids[::-1]
