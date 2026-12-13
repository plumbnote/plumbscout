"""The Microsoft Store MSIX manifest and logos (makeappx itself runs in CI on Windows)."""

from __future__ import annotations

import importlib.util
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
NS = {"m": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
      "rescap": "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"}


def _module():
    spec = importlib.util.spec_from_file_location("build_msix", REPO_ROOT / "packaging" / "msix" / "build_msix.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_manifest_defaults_and_full_trust_entry_point():
    root = ET.fromstring(_module().render_manifest("1.2.0", env={}))
    identity = root.find("m:Identity", NS)
    assert (identity.get("Name"), identity.get("Publisher"), identity.get("Version")) == (
        "Plumbnote.PlumbScout", "CN=Plumbnote", "1.2.0.0")
    assert root.find("m:Properties/m:PublisherDisplayName", NS).text == "Plumbnote"
    app = root.find("m:Applications/m:Application", NS)
    assert (app.get("Executable"), app.get("EntryPoint")) == ("PlumbScout.exe", "Windows.FullTrustApplication")
    assert root.find("m:Capabilities/rescap:Capability", NS).get("Name") == "runFullTrust"


def test_manifest_uses_the_partner_center_values_escaped():
    env = {"MSIX_IDENTITY_NAME": "12345Plumbnote.PlumbScout", "MSIX_PUBLISHER": 'CN=ABC-123, O="X & Y"',
           "MSIX_PUBLISHER_DISPLAY_NAME": "Plumbnote <Nikolas>"}
    root = ET.fromstring(_module().render_manifest("1.2.0", env=env))
    identity = root.find("m:Identity", NS)
    assert (identity.get("Name"), identity.get("Publisher")) == (env["MSIX_IDENTITY_NAME"], env["MSIX_PUBLISHER"])
    assert root.find("m:Properties/m:PublisherDisplayName", NS).text == "Plumbnote <Nikolas>"


def test_logos_are_made_at_the_store_sizes(tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image

    mod = _module()
    mod.write_logos(tmp_path)
    for name, size in mod.LOGOS.items():
        with Image.open(tmp_path / name) as image:
            assert image.size == (size, size)
