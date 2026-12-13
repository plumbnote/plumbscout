"""Entrypoint for the PlumbScout native PySide6 Qt 6 desktop application."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtCore import QStandardPaths, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from plumbscout import __version__
from plumbscout.config import PlumbScoutConfig, config_to_dict, create_default_config
from plumbscout.providers import load_theme_preference
from plumbscout.ui.main_window import PlumbScoutMainWindow
from plumbscout.ui.theme import apply_theme


def _resolve_asset(relative: str) -> Path:
    """Resolve bundled asset path for both editable installs and PyInstaller bundles."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    candidate = base / relative
    if candidate.exists():
        return candidate
    return Path(__file__).resolve().parents[1] / relative


def create_application(argv: Optional[Sequence[str]] = None) -> QApplication:
    """Return existing QApplication or create and theme a new one."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName("PlumbScout")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Plumbnote")

    ico_path = _resolve_asset("assets/plumbscout.ico")
    logo_path = _resolve_asset("assets/logo.png")
    if ico_path.exists():
        app.setWindowIcon(QIcon(str(ico_path)))
    elif logo_path.exists():
        app.setWindowIcon(QIcon(str(logo_path)))

    apply_theme(app, load_theme_preference())
    return app


def default_gui_config() -> PlumbScoutConfig:
    """Defaults with history and cache in the per-user app data folder, not the working directory.

    The Start Menu shortcut starts in the home folder, so a relative ``.history`` would land there.
    """
    data_dir = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
    flat = config_to_dict(create_default_config())
    flat.update(history_dir=str(data_dir / "history"), cache_dir=str(data_dir / "cache"))
    return PlumbScoutConfig.from_dict(flat)


def create_main_window(config: Optional[PlumbScoutConfig] = None) -> PlumbScoutMainWindow:
    """Instantiate the PlumbScoutMainWindow with the given or default config."""
    return PlumbScoutMainWindow(config=config or default_gui_config())


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Launch the PlumbScout native Qt 6 desktop application.

    Pass ``--smoke-test`` to build and show the main window, then quit cleanly
    via a QTimer and exit 0 (used by PyInstaller executable verification).
    """
    raw_args = list(argv) if argv is not None else sys.argv[1:]
    smoke_test = "--smoke-test" in raw_args
    qt_argv = [sys.argv[0], *[a for a in raw_args if a != "--smoke-test"]]

    app = create_application(qt_argv)
    window = create_main_window()
    window.show()
    if not smoke_test:
        window.start_update_check()  # background thread; off via Help menu or PLUMBSCOUT_NO_UPDATE_CHECK
        QTimer.singleShot(0, window.open_guide_on_first_run)  # once per user, after the window paints

    if smoke_test:
        def _finish_smoke() -> None:
            window.close()
            app.quit()

        QTimer.singleShot(250, _finish_smoke)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
