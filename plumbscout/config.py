"""Configuration models and validation for PlumbScout."""

import ipaddress
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional, Set
from urllib.parse import urlparse


class ConfigValidationError(Exception):
    """Raised when configuration fails validation."""
    pass


def read_config_json(path: Path | str) -> Any:
    """Parse a JSON config file, accepting a UTF-8 or UTF-16 byte-order mark.

    Windows PowerShell's ``>`` (e.g. ``plumbscout templates X > scout.json``) writes
    a BOM, which plain ``utf-8`` decoding rejects.
    """
    raw = Path(path).read_bytes()
    encoding = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    return json.loads(raw.decode(encoding))


def legacy_history_candidates(config_path: Optional[Path | str] = None) -> list:
    """Where versions before 1.2.0 kept a config's history: its relative history_dir (default
    ``.history``) under the working directory, or under the home folder (the desktop app's Start
    Menu shortcut starts there). Shared by the CLI warning and the desktop app's notice."""
    raw = ".history"
    if config_path is not None:
        try:
            raw = read_config_json(config_path).get("history_dir") or ".history"
        except (OSError, ValueError, AttributeError):
            pass
    if not isinstance(raw, str) or Path(raw).is_absolute():
        return []  # an absolute folder did not move
    return [Path(raw), Path.home() / raw]


@dataclass
class ExtractionConfig:
    """Mapping of declared output fields to expected types and optional column indexes."""
    schema: Dict[str, str] = field(default_factory=dict)  # field name -> type string
    required_fields: Set[str] = field(default_factory=set)
    price_fields: Set[str] = field(default_factory=set)
    unique_key_fields: Set[str] = field(default_factory=set)
    column_indexes: Dict[str, int] = field(default_factory=dict)  # field name -> 0-based column index
    decimal_separator: Optional[str] = None  # "," or "." for price cells; None infers it per cell
    table_index: Optional[int] = None  # 0-based table (any nesting depth); None tries every table


@dataclass
class RetrievalConfig:
    """Settings for permitted page retrieval."""
    allowlist: Set[str] = field(default_factory=set)
    max_redirects: int = 5
    pacing_delay: float = 1.0
    cache_dir: Optional[Path] = field(default=None)
    timeout: float = 30.0  # seconds per network operation
    max_response_bytes: int = 10 * 1024 * 1024
    allow_private_hosts: bool = False  # loopback/LAN/link-local targets are refused unless enabled

    def limits(self) -> Dict[str, Any]:
        """The keys with no GUI control, so code that rebuilds a flat config can carry them over."""
        return {
            "timeout": self.timeout,
            "max_response_bytes": self.max_response_bytes,
            "allow_private_hosts": self.allow_private_hosts,
        }


#: Snapshots kept per history folder by default: 0 keeps all. History is never deleted
#: unless the user sets a retention (``keep_snapshots`` or ``--keep N``).
DEFAULT_KEEP_SNAPSHOTS = 0


@dataclass
class SnapshotConfig:
    """Settings for persisted snapshot history."""
    history_dir: Path = field(default_factory=lambda: Path(".history"))
    keep_snapshots: int = DEFAULT_KEEP_SNAPSHOTS  # 0 keeps every snapshot


_KNOWN_KEYS = {
    "schema", "required_fields", "price_fields", "unique_key_fields", "column_indexes",
    "decimal_separator", "table_index", "allowlist", "max_redirects", "pacing_delay", "cache_dir",
    "timeout", "max_response_bytes", "allow_private_hosts", "history_dir", "keep_snapshots",
}


def normalize_host(entry: str) -> str:
    """``"https://Example.com/x"``, ``"example.com."`` and ``"EXAMPLE.com"`` all become ``"example.com"``.

    Internationalised names become their IDNA (punycode) form, as ``urlparse`` sees them on the wire.
    Returns ``""`` for something that is not a host name.
    """
    text = str(entry).strip()
    try:
        return ipaddress.ip_address(text.strip("[]")).compressed  # "::1" has no URL form to parse
    except ValueError:
        pass
    try:
        host = urlparse(text if "://" in text else "//" + text).hostname or ""
    except ValueError:
        return ""
    host = host.rstrip(".")
    try:
        host = host.encode("idna").decode("ascii") if host else ""
    except UnicodeError:
        return ""
    return host if re.fullmatch(r"[a-z0-9.:_-]+", host) else ""


def _str_list(data: Dict[str, Any], key: str, default: list) -> Set[str]:
    value = data.get(key, default)
    if value is None:
        value = []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigValidationError(f"{key} must be a list of strings")
    return set(value)


def _optional_dir(data: Dict[str, Any], key: str) -> Optional[Path]:
    value = data.get(key)
    if value in (None, ""):
        return None
    if not isinstance(value, (str, Path)):
        raise ConfigValidationError(f"{key} must be a folder path (a string)")
    return Path(value)


@dataclass
class PlumbScoutConfig:
    """Main configuration assembled from sub-configs."""
    extraction: ExtractionConfig = field(default_factory=ExtractionConfig)
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    snapshot: SnapshotConfig = field(default_factory=SnapshotConfig)
    # Keys PlumbScout's engine does not read ("alerts", notes, keys of newer versions); kept so
    # that a file loaded and saved again (GUI "Save Config") does not lose them.
    extras: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlumbScoutConfig":
        """Create a PlumbScoutConfig from a dictionary, applying sensible defaults and validating."""
        if not isinstance(data, dict):
            raise ConfigValidationError("the configuration must be a JSON object")
        schema = data.get("schema", {"sku": "str", "price": "decimal"})
        if not isinstance(schema, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in schema.items()
        ):
            raise ConfigValidationError('schema must map field names to types, e.g. {"sku": "str"}')
        column_indexes = data.get("column_indexes") or {}
        if not isinstance(column_indexes, dict):
            raise ConfigValidationError("column_indexes must map field names to column numbers")
        allowlist = set()
        for entry in _str_list(data, "allowlist", []):
            host = normalize_host(entry)
            if not host:
                raise ConfigValidationError(f"allowlist entry {entry!r} is not a domain name")
            allowlist.add(host)
        history_dir = _optional_dir(data, "history_dir") or Path(".history")

        extraction = ExtractionConfig(
            schema=dict(schema),
            required_fields=_str_list(data, "required_fields", ["sku", "price"]),
            price_fields=_str_list(data, "price_fields", ["price"]),
            unique_key_fields=_str_list(data, "unique_key_fields", ["sku"]),
            column_indexes=dict(column_indexes),
            decimal_separator=data.get("decimal_separator") or None,
            table_index=data.get("table_index"),
        )
        retrieval = RetrievalConfig(
            allowlist=allowlist,
            max_redirects=data.get("max_redirects", 5),
            pacing_delay=data.get("pacing_delay", 1.0),
            cache_dir=_optional_dir(data, "cache_dir"),
            timeout=data.get("timeout", 30.0),
            max_response_bytes=data.get("max_response_bytes", 10 * 1024 * 1024),
            allow_private_hosts=data.get("allow_private_hosts", False) is True,
        )
        snapshot = SnapshotConfig(
            history_dir=history_dir,
            keep_snapshots=data.get("keep_snapshots", DEFAULT_KEEP_SNAPSHOTS),
        )
        cls._validate(retrieval, extraction, snapshot)
        extras = {k: v for k, v in data.items() if k not in _KNOWN_KEYS}
        return cls(extraction, retrieval, snapshot, extras)

    @staticmethod
    def _validate(retrieval: RetrievalConfig, extraction: ExtractionConfig, snapshot: SnapshotConfig) -> None:
        # Pacing delay: finite, non-negative
        if isinstance(retrieval.pacing_delay, bool) or not isinstance(retrieval.pacing_delay, (int, float)):
            raise ConfigValidationError("pacing_delay must be a number")
        if retrieval.pacing_delay < 0:
            raise ConfigValidationError("pacing_delay must be non-negative")
        if not math.isfinite(retrieval.pacing_delay):
            raise ConfigValidationError("pacing_delay must be finite")

        for name in ("timeout", "max_response_bytes"):
            value = getattr(retrieval, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ConfigValidationError(f"{name} must be a positive number")

        # Max redirects: non-negative integer
        if isinstance(retrieval.max_redirects, bool) or not isinstance(retrieval.max_redirects, int):
            raise ConfigValidationError("max_redirects must be an integer")
        if retrieval.max_redirects < 0:
            raise ConfigValidationError("max_redirects must be non-negative")

        if extraction.decimal_separator not in (None, ",", "."):
            raise ConfigValidationError('decimal_separator must be "," or "." (or omitted to infer it)')
        index = extraction.table_index
        if index is not None and (isinstance(index, bool) or not isinstance(index, int) or index < 0):
            raise ConfigValidationError("table_index must be a non-negative integer (0 is the first table)")
        keep = snapshot.keep_snapshots
        if isinstance(keep, bool) or not isinstance(keep, int) or keep < 0:
            raise ConfigValidationError("keep_snapshots must be a non-negative integer (0 keeps all)")

        # Unique key fields must be non-empty
        if not extraction.unique_key_fields:
            raise ConfigValidationError("unique_key_fields must not be empty")

        # Column indexes: non-negative integers
        for field_name, idx in extraction.column_indexes.items():
            if isinstance(idx, bool) or not isinstance(idx, int):
                raise ConfigValidationError(f"column_indexes['{field_name}'] must be an integer")
            if idx < 0:
                raise ConfigValidationError(f"column_indexes['{field_name}'] must be non-negative")
            if field_name not in extraction.schema:
                raise ConfigValidationError(f"column_indexes references unknown field '{field_name}'")


def load_config(path: Path | str) -> PlumbScoutConfig:
    """Read and validate a config file.

    Relative ``history_dir`` and ``cache_dir`` are resolved against the config file's folder,
    so a scheduled job finds the same history whatever its working directory is.
    Raises ``ConfigValidationError`` (with the file name) for invalid JSON or settings, and
    ``OSError`` when the file cannot be read.
    """
    path = Path(path)
    try:
        data = read_config_json(path)
    except ValueError as exc:  # JSONDecodeError and UnicodeDecodeError
        raise ConfigValidationError(f"Invalid JSON in {path}: {exc}") from exc
    try:
        cfg = PlumbScoutConfig.from_dict(data)
    except ConfigValidationError as exc:
        raise ConfigValidationError(f"{path}: {exc}") from exc
    base = path.resolve().parent
    if not cfg.snapshot.history_dir.is_absolute():
        cfg.snapshot.history_dir = base / cfg.snapshot.history_dir
    if cfg.retrieval.cache_dir is not None and not cfg.retrieval.cache_dir.is_absolute():
        cfg.retrieval.cache_dir = base / cfg.retrieval.cache_dir
    return cfg


def config_to_dict(config: PlumbScoutConfig) -> Dict[str, Any]:
    """Flatten a config into a JSON-serializable dict accepted by ``from_dict`` (extras included)."""
    cache_dir = config.retrieval.cache_dir
    return {
        **config.extras,
        "schema": dict(config.extraction.schema),
        "required_fields": sorted(config.extraction.required_fields),
        "price_fields": sorted(config.extraction.price_fields),
        "unique_key_fields": sorted(config.extraction.unique_key_fields),
        "column_indexes": dict(config.extraction.column_indexes),
        "decimal_separator": config.extraction.decimal_separator,
        "table_index": config.extraction.table_index,
        "allowlist": sorted(config.retrieval.allowlist),
        "max_redirects": config.retrieval.max_redirects,
        "pacing_delay": config.retrieval.pacing_delay,
        **config.retrieval.limits(),
        "cache_dir": None if cache_dir is None else str(cache_dir),
        "history_dir": str(config.snapshot.history_dir),
        "keep_snapshots": config.snapshot.keep_snapshots,
    }


def create_default_config() -> PlumbScoutConfig:
    """Return a fully validated default PlumbScoutConfig."""
    return PlumbScoutConfig.from_dict({
        "schema": {"sku": "str", "price": "decimal"},
        "required_fields": ["sku", "price"],
        "price_fields": ["price"],
        "unique_key_fields": ["sku"],
        "column_indexes": {},
        "allowlist": [],
        "max_redirects": 5,
        "pacing_delay": 1.0,
        "cache_dir": Path(".cache"),
        "history_dir": Path(".history"),
    })