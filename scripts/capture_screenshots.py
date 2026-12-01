"""Render README screenshots of every PlumbScout view with realistic demo data.

    python scripts/capture_screenshots.py [--out docs/screenshots] [--theme dark|light]

Runs fully offscreen in a temporary working directory: it never touches your
real snapshot history, cache, or QSettings.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":  # the offscreen platform ships no fonts on Windows
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QSettings  # noqa: E402

from plumbscout.alerts import AlertRules  # noqa: E402
from plumbscout.gui import create_application  # noqa: E402
from plumbscout.templates import get_template  # noqa: E402
from plumbscout.ui.main_window import PlumbScoutMainWindow  # noqa: E402

MONDAY = [
    ("VALVE-15", "Brass Ball Valve 15mm", "14.90"),
    ("VALVE-22", "Brass Ball Valve 22mm", "19.40"),
    ("PIPE-15", "Copper Pipe 15mm (3m)", "21.80"),
    ("PIPE-22", "Copper Pipe 22mm (3m)", "34.60"),
    ("ELBOW-15", "Press-fit Elbow 15mm", "3.25"),
    ("TEE-22", "Press-fit Tee 22mm", "6.90"),
    ("TRV-01", "Thermostatic Radiator Valve", "27.50"),
    ("PTFE-12", "PTFE Tape 12mm x 12m", "0.85"),
    ("FLUX-250", "Soldering Flux 250g", "8.40"),
    ("PUMP-60", "Circulating Pump 25-60", "189.00"),
]
FRIDAY = [
    ("VALVE-15", "Brass Ball Valve 15mm", "16.90"),   # +13.4%
    ("VALVE-22", "Brass Ball Valve 22mm", "19.40"),
    ("PIPE-15", "Copper Pipe 15mm (3m)", "24.90"),    # +14.2%
    ("PIPE-22", "Copper Pipe 22mm (3m)", "34.60"),
    ("ELBOW-15", "Press-fit Elbow 15mm", "3.25"),
    ("TEE-22", "Press-fit Tee 22mm", "6.90"),
    ("TRV-01", "Thermostatic Radiator Valve", "21.90"),  # -20.4%
    ("PTFE-12", "PTFE Tape 12mm x 12m", "0.85"),
    ("PUMP-60", "Circulating Pump 25-60", "199.00"),  # +5.3%
    ("PUMP-70", "Circulating Pump 25-70", "229.00"),  # added
]  # FLUX-250 removed


def _html(rows) -> str:
    body = "".join(f"<tr><td>{s}</td><td>{n}</td><td>{p}</td></tr>" for s, n, p in rows)
    return f"<html><body><h1>Supplier price list</h1><table>{body}</table></body></html>"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "screenshots")
    parser.add_argument("--theme", choices=["dark", "light"], default="dark")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    work = Path(tempfile.mkdtemp(prefix="plumbscout-shots-"))
    os.chdir(work)
    source = work / "supplier-catalogue.html"

    app = create_application(["plumbscout-screenshots"])
    from PySide6.QtGui import QFont, QFontDatabase

    families = set(QFontDatabase.families())
    for family in ("Segoe UI", "Inter", "DejaVu Sans", "Helvetica Neue", "Arial"):
        if family in families:
            app.setFont(QFont(family, 10))
            break
    win = PlumbScoutMainWindow(
        settings=QSettings(str(work / "ui.ini"), QSettings.Format.IniFormat),
        providers_path=work / "providers.json",
        settings_path=work / "settings.json",
    )
    win.apply_theme_mode(args.theme)
    win.resize(1280, 800)
    win.show()
    app.processEvents()

    tmpl = get_template("named_catalogue")
    win.schema_mapper.apply_template(tmpl, load_sample_html=False)
    source.write_text(_html(MONDAY), encoding="utf-8")
    win.schema_mapper.load_html_text(source.read_text(encoding="utf-8"))
    win.schema_mapper._on_inspect_table()
    win.schema_mapper.run_preview()

    # Relative paths keep the machine's username out of the published images.
    panel = win.scanner_panel
    panel.set_config(win._build_merged_config())
    panel.set_source(source.name)
    panel.history_edit.setText(".history")
    panel.cache_edit.setText(".cache")
    panel.allowlist.addItem("supplier.example.com")
    panel.trigger_scan(save=True, wait=True)
    app.processEvents()

    source.write_text(_html(FRIDAY), encoding="utf-8")
    panel.spin_auto_minutes.setValue(60)
    panel.trigger_scan(save=True, wait=True)
    panel.set_auto_scan_enabled(True)
    app.processEvents()

    win.diff_panel.set_alert_rules(
        AlertRules(enabled=True, max_price_increase_pct=10.0, max_price_decrease_pct=15.0, max_removed_count=1)
    )

    def shot(name: str, widget=None) -> None:
        app.processEvents()
        (widget or win).grab().save(str(out / f"{name}.png"))
        print(f"wrote {out / name}.png")

    win.tabs.setCurrentIndex(win.TAB_SCHEMA)
    shot("schema-mapper")
    win.tabs.setCurrentIndex(win.TAB_SCANNER)
    shot("scanner")
    win.tabs.setCurrentIndex(win.TAB_DIFF)
    shot("price-diff")
    win.tabs.setCurrentIndex(win.TAB_HISTORY)
    win.history_panel.refresh_history()
    shot("history")

    gallery = win.schema_mapper.create_template_gallery()
    gallery.select_template("inventory_tiered")
    gallery.show()
    shot("template-gallery", gallery)
    gallery.close()

    panel.set_auto_scan_enabled(False)
    win.close()
    app.processEvents()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
