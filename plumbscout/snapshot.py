"""Persisted snapshot history with deterministic added/changed/removed reports and JSON/CSV exports."""

import csv
import io
import json
import os
import re
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .config import SnapshotConfig


_LEGACY_SCI_RE = re.compile(r"^-?\d(\.\d+)?E\+\d+$")
_SNAPSHOT_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

#: Name of the file holding the id of the newest snapshot, so a scan need not read every snapshot.
LATEST_POINTER = "LATEST"


def decimal_str(value: Decimal) -> str:
    """Canonical plain-notation text: Decimal('20.00') -> '20' (never '2E+1')."""
    return format(value.normalize(), "f")


def canonical_data(data: Any, price_fields: Iterable[str] = ()) -> Dict[str, Any]:
    """Canonical record data. Only ``price_fields`` get the legacy fix-up below.

    Snapshots written before 1.2.0 stored round prices in scientific notation
    ("2E+1"). That is undone for prices only: a SKU or name such as "1E+5" is
    text and must stay exactly as scraped.
    """
    data = _canonical(data) if isinstance(data, dict) else {}
    for name in price_fields:
        value = data.get(name)
        if isinstance(value, str) and _LEGACY_SCI_RE.match(value):
            data[name] = decimal_str(Decimal(value))
    return data


def _canonical(obj):
    """Convert an object to a JSON‑serialisable canonical form.

    Decimals are normalised so that Decimal('10.0') and Decimal('10.00') compare equal.
    """
    if isinstance(obj, Decimal):
        return decimal_str(obj)
    if isinstance(obj, dict):
        return {k: _canonical(v) for k, v in sorted(obj.items())}
    if isinstance(obj, list):
        return [_canonical(v) for v in obj]
    return obj


def _read_snapshot_file(path: Path) -> Optional[Dict[str, Any]]:
    """Load one snapshot file.

    Returns None for invalid JSON, unreadable files, and JSON that is not a
    snapshot (no ``records`` key). Matches ``latest_snapshot`` selection.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, UnicodeError):
        return None
    if isinstance(data, dict) and "records" in data:
        return data
    return None


class SnapshotHistory:
    """Manages persisted snapshots of catalogue tables.

    Snapshots are stored under UUID‑named files to avoid using user keys as filenames.
    Each snapshot file contains {id, created_at, records: [{unique_key, data}]}.
    """

    def __init__(self, config: SnapshotConfig) -> None:
        self.config = config
        self._history_dir = config.history_dir

    # ------------------------------------------------------------------
    # Atomic save
    # ------------------------------------------------------------------
    def save_snapshot(self, records: List[Dict[str, Any]], skipped_rows: int = 0,
                      snap_id: Optional[str] = None) -> str:
        """Persist a snapshot atomically.

        Args:
            records: list of dicts, each containing at least ``unique_key`` and ``data``.

        Returns:
            The UUID of the created snapshot.
        """
        self._history_dir.mkdir(parents=True, exist_ok=True)
        snap_id = snap_id or str(uuid.uuid4())
        # Canonicalize records so Decimal values become strings before JSON serialization
        canonical_records = _canonical(records)
        # created_at orders history, so keep it strictly increasing: back-to-back saves can
        # share a clock tick on Windows.
        # Naive UTC, the format every existing snapshot uses.
        created = datetime.now(timezone.utc).replace(tzinfo=None)
        newest = self.latest_snapshot()
        if newest is not None:
            try:
                previous = datetime.fromisoformat(newest.get("created_at"))
                if created <= previous:
                    created = previous + timedelta(microseconds=1)
            except (TypeError, ValueError):
                pass
        snap = {
            "id": snap_id,
            "created_at": created.isoformat(),
            "records": canonical_records,
            # Rows the extractor skipped as headings; a later rise next to removals is suspicious.
            "skipped_rows": skipped_rows,
        }
        # Atomic write via tempfile + os.replace
        fd, tmp_path = tempfile.mkstemp(dir=self._history_dir, suffix=".tmp.json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(snap, f, indent=2)
            final_path = self._history_dir / f"{snap_id}.json"
            os.replace(tmp_path, final_path)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        self._write_pointer(snap_id)
        return snap_id

    def _write_pointer(self, snap_id: str) -> None:
        pointer = self._history_dir / LATEST_POINTER
        tmp = pointer.with_suffix(".tmp")
        tmp.write_text(snap_id, encoding="utf-8")
        os.replace(tmp, pointer)

    def prune(self, keep: int) -> int:
        """Delete the oldest snapshots beyond the newest ``keep`` (0 keeps all). Returns how many."""
        if keep <= 0 or not self._history_dir.exists():
            return 0
        if sum(1 for _ in self._history_dir.glob("*.json")) <= keep:  # cheap check first
            return 0
        removed = 0
        for entry in self.list_snapshots()[keep:]:
            try:
                Path(entry["path"]).unlink()
                removed += 1
            except OSError:
                pass
        return removed

    # ------------------------------------------------------------------
    # Loading helpers
    # ------------------------------------------------------------------
    def latest_snapshot(self) -> Optional[Dict[str, Any]]:
        """Return the most recent snapshot or None if no snapshots exist.

        Ordered like ``list_snapshots``: ``created_at`` first, file mtime as tie-break.
        mtime alone is unreliable (coarse on Windows, reset by a git checkout of a
        committed history). Only files whose content contains a ``records`` key are
        treated as snapshots, so a stray config JSON is not mistaken for one.
        """
        if not self._history_dir.exists():
            return None
        try:
            pointed = (self._history_dir / LATEST_POINTER).read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            pointed = ""
        if _SNAPSHOT_ID_RE.match(pointed):
            data = _read_snapshot_file(self._history_dir / f"{pointed}.json")
            if data is not None:
                return data
        # No pointer (history from before 1.2.0, or it was deleted): read them all once.
        best: Optional[Dict[str, Any]] = None
        best_key: Optional[tuple] = None
        for f in self._history_dir.glob("*.json"):
            data = _read_snapshot_file(f)
            if data is None:
                continue
            try:
                mtime = f.stat().st_mtime
            except OSError:
                mtime = 0.0
            created_at = data.get("created_at")
            key = (created_at if isinstance(created_at, str) else "", mtime)
            if best_key is None or key > best_key:
                best, best_key = data, key
        return best

    def load_snapshot(self, snap_id: str) -> Optional[Dict[str, Any]]:
        """Load a specific snapshot by its UUID."""
        path = self._history_dir / f"{snap_id}.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None

    # ------------------------------------------------------------------
    # Listing and exporting
    # ------------------------------------------------------------------
    def list_snapshots(self) -> List[Dict[str, Any]]:
        """Return metadata for every stored snapshot, newest first.

        Invalid JSON and non-snapshot files are skipped. Order is
        ``created_at`` descending, then file mtime descending.
        """
        snapshots: List[Dict[str, Any]] = []
        if not self._history_dir.exists():
            return snapshots
        indexed: List[tuple] = []
        for f in self._history_dir.glob("*.json"):
            data = _read_snapshot_file(f)
            if data is None:
                continue
            records = data.get("records", [])
            try:
                record_count = len(records)
            except TypeError:
                record_count = 0
            try:
                mtime = f.stat().st_mtime
            except OSError:
                mtime = 0.0
            created_at = data.get("created_at")
            created_key = created_at if isinstance(created_at, str) else ""
            indexed.append((created_key, mtime, {
                "id": data.get("id"),
                "created_at": created_at,
                "record_count": record_count,
                "path": str(f),
            }))
        indexed.sort(key=lambda item: (item[0], item[1]), reverse=True)
        snapshots.extend(item[2] for item in indexed)
        return snapshots

    def export_json(self) -> str:
        """Export every snapshot, oldest first, as ``[{id, created_at, records}]``."""
        snapshots: List[Dict[str, Any]] = []
        for entry in reversed(self.list_snapshots()):
            data = _read_snapshot_file(Path(entry["path"]))
            if data is None or not isinstance(data.get("records"), list):
                continue
            snapshots.append({"id": data.get("id"), "created_at": data.get("created_at"),
                              "records": data["records"]})
        return json.dumps(snapshots, indent=2)

    def export_csv(self) -> str:
        """Export all snapshot records as a flattened CSV string.

        Columns: id, created_at, unique_key, data_json
        """
        if not self._history_dir.exists():
            return ""
        rows: List[Dict[str, Any]] = []
        for f in sorted(self._history_dir.glob("*.json")):
            data = _read_snapshot_file(f)
            if data is None:
                continue
            records = data.get("records", [])
            if not isinstance(records, list):
                continue
            for rec in records:
                if not isinstance(rec, dict):
                    continue
                row = {
                    "id": data.get("id"),
                    "created_at": data.get("created_at"),
                    "unique_key": rec.get("unique_key"),
                    "data_json": json.dumps(rec.get("data", {})),
                }
                rows.append(row)
        if not rows:
            return ""
        fieldnames = list(rows[0].keys())
        output = io.StringIO()
        writer = csv.DictWriter(
            output,
            fieldnames=fieldnames,
            extrasaction="ignore",
            restval="",
            lineterminator="\n",
        )
        writer.writeheader()
        for row in rows:
            sanitized = {}
            for k, v in row.items():
                text = str(v) if v is not None else ""
                if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
                    text = "'" + text
                sanitized[k] = text
            writer.writerow(sanitized)
        return output.getvalue()

    # ------------------------------------------------------------------
    # Change detection
    # ------------------------------------------------------------------
    @staticmethod
    def compare_records(current_records: List[Dict[str, Any]],
                       previous_records: List[Dict[str, Any]],
                       price_fields: Iterable[str] = ()) -> Dict[str, List]:
        """Determine added, changed and removed records between two snapshot states.

        Comparison is based on ``unique_key`` and uses canonical Decimal encoding
        for all numeric field values, so Decimal('10.0') == Decimal('10.00').

        Lists are sorted for determinism.

        Returns a dict with keys ``added``, ``changed``, ``removed`` each a sorted list
        of unique_key strings, and a ``counts`` dict.
        """
        prev_map: Dict[str, Any] = {}
        for r in previous_records:
            key = r.get("unique_key", "")
            if key:
                prev_map[key] = canonical_data(r.get("data", {}), price_fields)

        curr_map: Dict[str, Any] = {}
        for r in current_records:
            key = r.get("unique_key", "")
            if key:
                curr_map[key] = canonical_data(r.get("data", {}), price_fields)

        added = sorted([k for k in curr_map if k not in prev_map])
        removed = sorted([k for k in prev_map if k not in curr_map])
        changed = sorted([k for k in curr_map
                          if k in prev_map and curr_map[k] != prev_map[k]])

        return {
            "added": added,
            "changed": changed,
            "removed": removed,
            "counts": {
                "added": len(added),
                "changed": len(changed),
                "removed": len(removed),
            },
        }


def save_snapshot(records: List[Dict[str, Any]], config: SnapshotConfig) -> str:
    """Convenience wrapper that creates a SnapshotHistory and saves a snapshot."""
    history = SnapshotHistory(config)
    return history.save_snapshot(records)


def latest_snapshot(config: SnapshotConfig) -> Optional[Dict[str, Any]]:
    """Convenience wrapper to retrieve the most recent snapshot."""
    history = SnapshotHistory(config)
    return history.latest_snapshot()


def compare_records(current_records: List[Dict[str, Any]],
                   previous_records: List[Dict[str, Any]],
                   price_fields: Iterable[str] = ()) -> Dict[str, List]:
    """Module‑level convenience for change detection."""
    return SnapshotHistory.compare_records(current_records, previous_records, price_fields)


# ----------------------------------------------------------------------
# History left behind by versions before 1.2.0
# ----------------------------------------------------------------------
def has_snapshots(history_dir: Path) -> bool:
    """True when ``history_dir`` holds at least one readable snapshot."""
    history_dir = Path(history_dir)
    return history_dir.is_dir() and any(_read_snapshot_file(f) is not None for f in history_dir.glob("*.json"))


def find_legacy_history(history_dir: Path, candidates: Iterable[Path]) -> Optional[Path]:
    """Return the first candidate folder with snapshots, but only while ``history_dir`` has none.

    Before 1.2.0 a relative history folder followed the working directory (the desktop app's
    Start Menu shortcut starts in the home folder), so an upgraded user's snapshots can sit there.
    """
    if has_snapshots(history_dir):
        return None
    target = Path(history_dir).resolve()
    for candidate in candidates:
        candidate = Path(candidate)
        if candidate.resolve() != target and has_snapshots(candidate):
            return candidate
    return None


def copy_history(source: Path, destination: Path) -> int:
    """Copy every snapshot (and the latest pointer) from ``source`` into ``destination``.

    Never moves or deletes anything. Refuses with ``FileExistsError`` when the destination
    already has snapshots, so two histories are never mixed. Returns the number copied.
    """
    import shutil

    source, destination = Path(source), Path(destination)
    if not has_snapshots(source):
        raise FileNotFoundError(f"no snapshots in {source}")
    if source.resolve() == destination.resolve():
        raise ValueError(f"{source} is already the history folder")
    if has_snapshots(destination):
        raise FileExistsError(f"{destination} already has snapshots; nothing was copied")
    destination.mkdir(parents=True, exist_ok=True)
    copied = 0
    for f in source.glob("*.json"):
        if _read_snapshot_file(f) is not None:
            shutil.copy2(f, destination / f.name)
            copied += 1
    if (source / LATEST_POINTER).is_file():
        shutil.copy2(source / LATEST_POINTER, destination / LATEST_POINTER)
    return copied
