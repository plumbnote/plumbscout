"""Capture the desktop app's screens for docs/design (see docs/UI_AUDIT.md).

    python scripts/capture_design_screenshots.py docs/design/after

Uses the real platform plugin (so text renders with the real fonts) but never puts a window
on screen (WA_DontShowOnScreen). The demo data lives in a fixed neutral folder
(C:/plumbnote-demo on Windows), so no user name or profile path appears in an image. Each page in both themes at 1280x800 and at the minimum window size,
plus the empty first screen, a failed scan, the guide and the command palette.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ["PLUMBSCOUT_NO_UPDATE_CHECK"] = "1"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path("C:/plumbnote-demo") if os.name == "nt" else Path(tempfile.gettempdir()) / "plumbnote-demo"
shutil.rmtree(TMP, ignore_errors=True)
TMP.mkdir(parents=True)
os.environ["PLUMBNOTE_HOME"] = str(TMP / "home")

from PySide6.QtCore import QSettings, Qt  # noqa: E402

QSettings.setDefaultFormat(QSettings.Format.IniFormat)
QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(TMP / "ini"))

from plumbscout.config import PlumbScoutConfig  # noqa: E402
from plumbscout.demo import DEMO_CONFIG, LAST_WEEK, THIS_WEEK, catalogue_html  # noqa: E402
from plumbscout.gui import create_application  # noqa: E402
from plumbscout.ui.main_window import PlumbScoutMainWindow  # noqa: E402

PAGES = ("schema", "scanner", "diff", "history")


def settle(app, rounds: int = 5) -> None:
    for _ in range(rounds):
        app.processEvents()


def new_window(app):
    window = PlumbScoutMainWindow(
        PlumbScoutConfig.from_dict({**DEMO_CONFIG, "history_dir": str(TMP / "empty-history")}),
        settings=QSettings(str(TMP / "window.ini"), QSettings.Format.IniFormat),
        providers_path=TMP / "home" / "providers.json", settings_path=TMP / "home" / "settings.json")
    offscreen(window).show()
    settle(app)
    return window


def offscreen(widget):
    widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    return widget


def shoot(widget, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    widget.grab().save(str(path))
    print(path.name)


def main(out: Path) -> int:
    app = create_application(["capture"])
    data = TMP / "data"
    data.mkdir(parents=True)
    last, this = data / "last-week.html", data / "this-week.html"
    last.write_text(catalogue_html("Sample supplier price list", LAST_WEEK), encoding="utf-8")
    this.write_text(catalogue_html("Sample supplier price list", THIS_WEEK), encoding="utf-8")

    window = new_window(app)
    for theme in ("dark", "light"):
        window.apply_theme_mode(theme)
        window.resize(1280, 800)
        window.tabs.setCurrentIndex(window.TAB_DIFF)
        settle(app)
        shoot(window, out / f"empty-diff-{theme}-1280x800.png")
        window.tabs.setCurrentIndex(window.TAB_HISTORY)
        settle(app)
        shoot(window, out / f"empty-history-{theme}-1280x800.png")

    # A failed scan: a source that does not exist.
    window.tabs.setCurrentIndex(window.TAB_SCANNER)
    window.scanner_panel.set_source(str(data / "missing.html"))
    window.scanner_panel.trigger_scan(save=True, wait=True)
    settle(app)
    for theme in ("dark", "light"):
        window.apply_theme_mode(theme)
        settle(app)
        shoot(window, out / f"error-scanner-{theme}-1280x800.png")

    # Real data: the demo catalogue, scanned last week and this week.
    window.apply_config(PlumbScoutConfig.from_dict({**DEMO_CONFIG, "history_dir": str(TMP / "history")}))
    window.schema_mapper.load_html_text(last.read_text(encoding="utf-8"))
    window.schema_mapper.run_preview()
    for source in (last, this):
        window.scanner_panel.set_source(str(source))
        window.scanner_panel.trigger_scan(save=True, wait=True)
        settle(app)
    window.history_panel.refresh_history()
    if window.history_panel.snapshots_table.rowCount():
        window.history_panel.snapshots_table.selectRow(0)
    settle(app)

    for theme in ("dark", "light"):
        window.apply_theme_mode(theme)
        for size in ((1280, 800), (window.minimumWidth(), window.minimumHeight())):
            window.resize(*size)
            for index, page in enumerate(PAGES):
                window.tabs.setCurrentIndex(index)
                settle(app)
                shoot(window, out / f"{page}-{theme}-{size[0]}x{size[1]}.png")
        window.resize(1280, 800)
        guide = window._guide if getattr(window, "_guide", None) else None
        if guide is None:
            from plumbscout.ui.guide_dialog import GuideDialog
            guide = window._guide = offscreen(GuideDialog(window.tabs.setCurrentIndex, window))
        guide.show()
        guide.start_tour(3)
        settle(app)
        shoot(guide, out / f"guide-{theme}.png")
        guide.close()
        palette = offscreen(window.create_command_palette())
        palette.show()
        settle(app)
        shoot(palette, out / f"palette-{theme}.png")
        palette.close()
    window.close()
    shutil.rmtree(TMP, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "design" / "after"))
