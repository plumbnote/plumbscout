"""Wrap the PyInstaller PlumbScout.exe into an unsigned .msix for Microsoft Store submission.

    python packaging/msix/build_msix.py --exe dist/PlumbScout.exe --version 1.3.0 --out dist-msix/PlumbScout.msix

Identity values come from MSIX_IDENTITY_NAME, MSIX_PUBLISHER and MSIX_PUBLISHER_DISPLAY_NAME
(set them to the values Partner Center shows after the app name is reserved; see
docs/MICROSOFT_STORE.md). The logos are made from assets/logo.png with Pillow, which only this
build step needs. The Store signs the package; an unsigned .msix cannot be installed directly.
"""

from __future__ import annotations

import argparse
import glob
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from string import Template
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DEFAULTS = {"MSIX_IDENTITY_NAME": "Plumbnote.PlumbScout", "MSIX_PUBLISHER": "CN=Plumbnote",
            "MSIX_PUBLISHER_DISPLAY_NAME": "Plumbnote"}
LOGOS = {"StoreLogo.png": 50, "Square44x44Logo.png": 44, "Square150x150Logo.png": 150}


def render_manifest(version: str, env=os.environ) -> str:
    """The AppxManifest.xml text for app ``version`` (``1.3.0`` becomes ``1.3.0.0``)."""
    def value(key: str) -> str:
        return escape(env.get(key) or DEFAULTS[key], {'"': "&quot;"})

    return Template((HERE / "AppxManifest.xml").read_text(encoding="utf-8")).substitute(
        identity_name=value("MSIX_IDENTITY_NAME"), publisher=value("MSIX_PUBLISHER"),
        publisher_display_name=value("MSIX_PUBLISHER_DISPLAY_NAME"), version=f"{version}.0")


def write_logos(assets: Path, source: Path = REPO / "assets" / "logo.png") -> None:
    from PIL import Image

    assets.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as image:
        image = image.convert("RGBA")
        for name, size in LOGOS.items():
            image.resize((size, size), Image.LANCZOS).save(assets / name)


def find_makeappx() -> str:
    found = shutil.which("makeappx")
    if found:
        return found
    pattern = r"C:\Program Files (x86)\Windows Kits\10\bin\10.*\x64\makeappx.exe"
    candidates = sorted(glob.glob(pattern))  # newest SDK last
    if not candidates:
        raise SystemExit("makeappx.exe not found: install the Windows 10/11 SDK")
    return candidates[-1]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, required=True, help="The built PlumbScout .exe")
    parser.add_argument("--version", required=True, help="App version, e.g. 1.3.0")
    parser.add_argument("--out", type=Path, required=True, help="The .msix to write")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        shutil.copy2(args.exe, stage / "PlumbScout.exe")
        (stage / "AppxManifest.xml").write_text(render_manifest(args.version), encoding="utf-8")
        write_logos(stage / "Assets")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([find_makeappx(), "pack", "/o", "/d", str(stage), "/p", str(args.out)], check=True)
    print(f"Wrote {args.out} (unsigned; submit it in Partner Center)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
