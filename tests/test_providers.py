"""Tests for PlumbCenter shared provider sync (~/.plumbnote/providers.json)."""

from __future__ import annotations

import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from plumbscout.gui import create_application, create_main_window
from plumbscout.providers import (
    default_providers_path,
    get_provider,
    list_providers,
    load_providers,
    sync_provider_summary,
)


def test_default_providers_path_respects_plumbnote_home(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("PLUMBNOTE_HOME", str(tmp_path))
    assert default_providers_path() == tmp_path / "providers.json"


def test_missing_and_corrupt_providers_json_return_empty_safely(tmp_path: Path):
    missing = tmp_path / "does_not_exist.json"
    assert load_providers(missing) == {"version": 1, "providers": {}, "defaults": {}}
    assert list_providers(missing) == []
    assert get_provider(path=missing) is None

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")
    assert load_providers(corrupt) == {"version": 1, "providers": {}, "defaults": {}}
    assert get_provider(path=corrupt) is None


def test_plumbscout_default_and_fallback_selection_without_leaking_secrets(tmp_path: Path):
    pfile = tmp_path / "providers.json"
    pfile.write_text(
        json.dumps(
            {
                "version": 1,
                "defaults": {"plumbscout": "zai"},
                "providers": {
                    "openai": {
                        "enabled": True,
                        "default_model": "gpt-4.1-mini",
                        "secret": "sk-super-secret-value-must-not-leak",
                    },
                    "zai": {
                        "enabled": True,
                        "default_model": "glm-4.7-flash",
                        "secret": "keyring",
                    },
                    "anthropic": {
                        "enabled": False,
                        "default_model": "claude-sonnet-4-20250514",
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    assert list_providers(pfile) == ["openai", "zai"]
    active = get_provider(path=pfile)
    assert active is not None
    assert active.id == "zai"
    assert active.default_model == "glm-4.7-flash"

    # Secret raw strings are never echoed back in to_dict or repr
    loaded = load_providers(pfile)
    serialized = json.dumps(loaded)
    assert "sk-super-secret-value-must-not-leak" not in serialized
    assert loaded["providers"]["openai"]["secret"] == "keyring"


def test_main_window_sync_plumbcenter_providers_updates_status_bar(tmp_path: Path):
    create_application(["plumbscout-test"])
    pfile = tmp_path / "providers.json"
    pfile.write_text(
        json.dumps(
            {
                "version": 1,
                "defaults": {"plumbscout": "ollama"},
                "providers": {
                    "ollama": {"enabled": True, "default_model": "llama3.2", "secret": "none"}
                },
            }
        ),
        encoding="utf-8",
    )
    app = create_application(["plumbscout-test"])
    win = create_main_window()
    try:
        summary = win.sync_plumbcenter_providers(pfile)
        assert summary["found"] is True
        assert summary["active"]["id"] == "ollama"
        assert "Ollama" in win._provider_label.text()
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()


def test_p1_strips_secrets_from_defaults_base_url_and_key_env(tmp_path: Path):
    pfile = tmp_path / "providers.json"
    pfile.write_text(
        json.dumps(
            {
                "version": 1,
                "defaults": {
                    "plumbscout": "openai",
                    "api_key": "sk-default-key-leak",
                    "other": "sk-unknown-raw-secret",
                },
                "providers": {
                    "openai": {
                        "enabled": True,
                        "base_url": "https://user:sk-url-pass-leak@api.openai.com/v1?api_key=sk-query-leak#frag",
                        "key_env": "sk-key-env-raw-secret",
                        "default_model": "gpt-4.1-mini",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    loaded = load_providers(pfile)
    dumped = json.dumps(loaded)
    assert "sk-default-key-leak" not in dumped
    assert "sk-unknown-raw-secret" not in dumped
    assert "sk-url-pass-leak" not in dumped
    assert "sk-query-leak" not in dumped
    assert "sk-key-env-raw-secret" not in dumped
    assert loaded["defaults"] == {"plumbscout": "openai"}
    assert loaded["providers"]["openai"]["base_url"] == "https://api.openai.com/v1"
    assert loaded["providers"]["openai"]["key_env"] == "OPENAI_API_KEY"


def test_p2_overflow_version_does_not_crash_loader_or_window(monkeypatch, tmp_path: Path):
    pfile = tmp_path / "providers.json"
    pfile.write_text('{"version": 1e999, "providers": {"ollama": {"enabled": true}}}', encoding="utf-8")
    monkeypatch.setenv("PLUMBNOTE_HOME", str(tmp_path))

    loaded = load_providers(pfile)
    assert loaded["version"] == 1
    assert "ollama" in loaded["providers"]

    app = create_application(["plumbscout-test"])
    win = create_main_window()
    try:
        assert "Ollama" in win._provider_label.text()
    finally:
        win.close()
        win.deleteLater()
        app.processEvents()
