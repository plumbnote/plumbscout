"""Configuration models and validation for PlumbScout."""

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional, Set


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


@dataclass
class ExtractionConfig:
    """Mapping of declared output fields to expected types and optional column indexes."""
    schema: Dict[str, str] = field(default_factory=dict)  # field name -> type string
    required_fields: Set[str] = field(default_factory=set)
    price_fields: Set[str] = field(default_factory=set)
    unique_key_fields: Set[str] = field(default_factory=set)
    column_indexes: Dict[str, int] = field(default_factory=dict)  # field name -> 0-based column index
    decimal_separator: Optional[str] = None  # "," or "." for price cells; None infers it per cell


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


@dataclass
class SnapshotConfig:
    """Settings for persisted snapshot history."""
    history_dir: Path = field(default_factory=lambda: Path(".history"))
    export_formats: Set[str] = field(default_factory=lambda: {"json", "csv"})
    deterministic_reporting: bool = True


@dataclass
class PlumbScoutConfig:
    """Main configuration assembled from sub-configs."""
    extraction: ExtractionConfig = field(default_factory=ExtractionConfig)
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)
    snapshot: SnapshotConfig = field(default_factory=SnapshotConfig)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlumbScoutConfig":
        """Create a PlumbScoutConfig from a dictionary, applying sensible defaults and validating."""
        # cache_dir: None means no cache (not cwd); empty string also means None
        raw_cache = data.get("cache_dir")
        cache_dir = Path(raw_cache) if raw_cache else None

        extraction = ExtractionConfig(
            schema=data.get("schema", {"sku": "str", "price": "decimal"}),
            required_fields=set(data.get("required_fields", ["sku", "price"])),
            price_fields=set(data.get("price_fields", ["price"])),
            unique_key_fields=set(data.get("unique_key_fields", ["sku"])),
            column_indexes=dict(data.get("column_indexes") or {}),
            decimal_separator=data.get("decimal_separator") or None,
        )
        retrieval = RetrievalConfig(
            allowlist=set(data.get("allowlist") or []),
            max_redirects=data.get("max_redirects", 5),
            pacing_delay=data.get("pacing_delay", 1.0),
            cache_dir=cache_dir,
            timeout=data.get("timeout", 30.0),
            max_response_bytes=data.get("max_response_bytes", 10 * 1024 * 1024),
            allow_private_hosts=data.get("allow_private_hosts", False) is True,
        )
        snapshot = SnapshotConfig(
            history_dir=Path(data.get("history_dir") or ".history"),
            export_formats=set(data.get("export_formats") or ["json", "csv"]),
            deterministic_reporting=data.get("deterministic_reporting", True),
        )
        cls._validate(retrieval, extraction, snapshot)
        return cls(extraction, retrieval, snapshot)

    @staticmethod
    def _validate(retrieval: RetrievalConfig, extraction: ExtractionConfig, snapshot: SnapshotConfig) -> None:
        if retrieval.cache_dir is not None and not isinstance(retrieval.cache_dir, Path):
            raise ConfigValidationError("cache_dir must be a Path-like object")

        # Pacing delay: finite, non-negative
        if not isinstance(retrieval.pacing_delay, (int, float)):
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
        if not isinstance(retrieval.max_redirects, int):
            raise ConfigValidationError("max_redirects must be an integer")
        if retrieval.max_redirects < 0:
            raise ConfigValidationError("max_redirects must be non-negative")

        if extraction.decimal_separator not in (None, ",", "."):
            raise ConfigValidationError('decimal_separator must be "," or "." (or omitted to infer it)')

        # Unique key fields must be non-empty
        if not extraction.unique_key_fields:
            raise ConfigValidationError("unique_key_fields must not be empty")

        # Column indexes: non-negative integers
        for field_name, idx in extraction.column_indexes.items():
            if not isinstance(idx, int):
                raise ConfigValidationError(f"column_indexes['{field_name}'] must be an integer")
            if idx < 0:
                raise ConfigValidationError(f"column_indexes['{field_name}'] must be non-negative")
            if field_name not in extraction.schema:
                raise ConfigValidationError(f"column_indexes references unknown field '{field_name}'")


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
        "export_formats": ["json", "csv"],
        "deterministic_reporting": True,
    })