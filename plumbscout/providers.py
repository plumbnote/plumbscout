"""Read-only PlumbCenter shared provider sync (~/.plumbnote/providers.json).

Reads AI provider metadata configured by PlumbCenter so PlumbScout stays in sync
with the Plumbnote desktop ecosystem. API keys are never written to JSON, logs,
exceptions, or returned metadata dicts.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PLUMBCENTER = "plumbcenter"
APP_ID = "plumbscout"
KEYRING_SERVICE = "plumbnote"

SUPPORTED_TYPES = (
    "openai",
    "anthropic",
    "gemini",
    "openrouter",
    "groq",
    "zai",
    "ollama",
    "kilo",
)

_TYPE_ALIASES = {
    "google": "gemini",
    "google/gemini": "gemini",
    "google-gemini": "gemini",
    "z.ai": "zai",
    "z-ai": "zai",
    "zhipu": "zai",
    "glm": "zai",
}

_CATALOG: Dict[str, Dict[str, Any]] = {
    "openai": {
        "name": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4.1-mini",
        "key_env": "OPENAI_API_KEY",
        "needs_key": True,
    },
    "anthropic": {
        "name": "Anthropic",
        "base_url": "https://api.anthropic.com",
        "default_model": "claude-sonnet-4-20250514",
        "key_env": "ANTHROPIC_API_KEY",
        "needs_key": True,
    },
    "gemini": {
        "name": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "default_model": "gemini-2.5-flash",
        "key_env": "GEMINI_API_KEY",
        "needs_key": True,
    },
    "openrouter": {
        "name": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "openai/gpt-4.1-mini",
        "key_env": "OPENROUTER_API_KEY",
        "needs_key": True,
    },
    "groq": {
        "name": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "key_env": "GROQ_API_KEY",
        "needs_key": True,
    },
    "zai": {
        "name": "Z.ai",
        "base_url": "https://api.z.ai/api/paas/v4",
        "default_model": "glm-4.6",
        "key_env": "ZAI_API_KEY",
        "needs_key": True,
    },
    "ollama": {
        "name": "Ollama",
        "base_url": "http://127.0.0.1:11434",
        "default_model": "llama3.2",
        "key_env": "",
        "needs_key": False,
    },
    "kilo": {
        "name": "Kilo",
        "base_url": "https://api.kilo.ai/api/gateway",
        "default_model": "kilo-auto/efficient",
        "key_env": "KILO_API_KEY",
        "needs_key": True,
    },
}

_SECRET_METHODS = {"", "keyring", "dpapi", "env", "none"}
_META_KEYS = {"version", "defaults", "providers"}
_SECRET_MARKERS = (
    "api_key",
    "apikey",
    "token",
    "password",
    "passwd",
    "secret",
    "credential",
    "authorization",
    "bearer",
)


@dataclass(frozen=True)
class Provider:
    """Configured PlumbCenter provider metadata (never holds raw key material)."""

    id: str
    type: str
    name: str
    enabled: bool
    base_url: str
    default_model: str
    secret: str = "keyring"
    key_env: str = ""
    needs_key: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "name": self.name,
            "enabled": self.enabled,
            "base_url": self.base_url,
            "default_model": self.default_model,
            "secret": self.secret if self.secret in _SECRET_METHODS else "keyring",
            "key_env": self.key_env,
            "needs_key": self.needs_key,
        }

    def __repr__(self) -> str:
        return f"Provider(id={self.id!r}, type={self.type!r}, enabled={self.enabled!r})"


ProviderConfig = Provider


def default_providers_path() -> Path:
    """Return ~/.plumbnote/providers.json or $PLUMBNOTE_HOME/providers.json."""
    home = os.environ.get("PLUMBNOTE_HOME")
    if home:
        return Path(home).expanduser() / "providers.json"
    return Path.home() / ".plumbnote" / "providers.json"


def _is_secret_key(key: str) -> bool:
    lowered = key.strip().lower()
    return any(marker in lowered for marker in _SECRET_MARKERS)


def _normalize_type(raw: str, provider_id: str) -> str:
    for candidate in (raw, provider_id):
        value = (candidate or "").strip().lower()
        value = _TYPE_ALIASES.get(value, value)
        if value in SUPPORTED_TYPES:
            return value
    fallback = (raw or provider_id or "").strip().lower()
    return _TYPE_ALIASES.get(fallback, fallback)


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off"):
            return False
    return default


def _parse_provider(fallback_id: str, raw: Dict[str, Any]) -> Optional[Provider]:
    provider_id = str(raw.get("id") or fallback_id).strip()
    if not provider_id or _is_secret_key(provider_id):
        return None
    provider_type = _normalize_type(str(raw.get("type") or raw.get("provider") or ""), provider_id)
    catalog = _CATALOG.get(provider_type, {})
    name = str(raw.get("name") or catalog.get("name") or provider_id).strip() or provider_id
    enabled = _as_bool(raw.get("enabled"), default=False)
    base_url = str(raw.get("base_url") or raw.get("url") or catalog.get("base_url") or "").strip()
    default_model = str(
        raw.get("default_model") or raw.get("model") or catalog.get("default_model") or ""
    ).strip()
    key_env = str(raw.get("key_env") or catalog.get("key_env") or "").strip()
    needs_key = _as_bool(
        raw.get("needs_key"),
        default=bool(catalog.get("needs_key", provider_type != "ollama")),
    )
    raw_secret = str(raw.get("secret") or "keyring").strip().lower()
    secret = raw_secret if raw_secret in _SECRET_METHODS else "keyring"
    return Provider(
        id=provider_id,
        type=provider_type,
        name=name,
        enabled=enabled,
        base_url=base_url,
        default_model=default_model,
        secret=secret,
        key_env=key_env,
        needs_key=needs_key,
    )


def _load_model(path: Optional[str | Path] = None) -> Tuple[Dict[str, Provider], Dict[str, str], int]:
    target = Path(path) if path is not None else default_providers_path()
    try:
        if not target.is_file():
            return {}, {}, 1
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return {}, {}, 1

    if not isinstance(data, dict):
        return {}, {}, 1

    try:
        version = int(data.get("version", 1))
    except (TypeError, ValueError):
        version = 1

    raw_defaults = data.get("defaults")
    defaults: Dict[str, str] = {}
    if isinstance(raw_defaults, dict):
        for k, v in raw_defaults.items():
            if isinstance(k, str) and isinstance(v, str) and v.strip():
                defaults[k.strip()] = v.strip()

    raw_providers = data.get("providers")
    entries: List[Tuple[str, Dict[str, Any]]] = []
    if isinstance(raw_providers, dict):
        for k, v in raw_providers.items():
            if isinstance(v, dict) and not _is_secret_key(str(k)):
                entries.append((str(k), v))
    elif isinstance(raw_providers, list):
        for idx, item in enumerate(raw_providers):
            if isinstance(item, dict):
                entries.append((str(item.get("id") or item.get("name") or idx), item))
    else:
        for k, v in data.items():
            if k not in _META_KEYS and isinstance(v, dict) and not _is_secret_key(str(k)):
                entries.append((str(k), v))

    providers: Dict[str, Provider] = {}
    for key, item in entries:
        parsed = _parse_provider(key, item)
        if parsed is not None:
            providers[parsed.id] = parsed
    return providers, defaults, version


def load_providers(path: Optional[str | Path] = None) -> Dict[str, Any]:
    """Load sanitized provider metadata from PlumbCenter providers.json."""
    providers, defaults, version = _load_model(path)
    return {
        "version": version,
        "providers": {pid: p.to_dict() for pid, p in providers.items()},
        "defaults": defaults,
    }


def list_providers(path: Optional[str | Path] = None) -> List[str]:
    """Return enabled provider IDs from PlumbCenter providers.json."""
    providers, _defaults, _version = _load_model(path)
    return [p.id for p in providers.values() if p.enabled]


def get_provider(
    name: Optional[str] = None,
    path: Optional[str | Path] = None,
) -> Optional[Provider]:
    """Resolve the active PlumbCenter provider for PlumbScout."""
    providers, defaults, _version = _load_model(path)
    if not providers:
        return None

    if name is None or name.strip().lower() in {PLUMBCENTER, APP_ID, "default"}:
        preferred = defaults.get(APP_ID)
        if preferred:
            for p in providers.values():
                if p.enabled and preferred.lower() in (p.id.lower(), p.name.lower(), p.type.lower()):
                    return p
        for p in providers.values():
            if p.enabled:
                return p
        return None

    wanted = name.strip().lower()
    for p in providers.values():
        if wanted in (p.id.lower(), p.name.lower(), p.type.lower()):
            return p
    return None


def sync_provider_summary(path: Optional[str | Path] = None) -> Dict[str, Any]:
    """Return a UI-safe summary of PlumbCenter provider sync state."""
    target = Path(path) if path is not None else default_providers_path()
    enabled = list_providers(target)
    active = get_provider(path=target)
    return {
        "path": str(target),
        "found": target.is_file(),
        "enabled_ids": enabled,
        "active": active.to_dict() if active is not None else None,
        "label": (
            f"PlumbCenter: {active.name} ({active.default_model})"
            if active is not None
            else "PlumbCenter: No active provider"
        ),
    }
