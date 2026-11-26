"""Entrypoint for the PlumbScout 1.0.0 native PySide6 Qt 6 desktop application."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from plumbscout import __version__
from plumbscout.config import PlumbScoutConfig, create_default_config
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


def create_main_window(config: Optional[PlumbScoutConfig] = None) -> PlumbScoutMainWindow:
    """Instantiate the PlumbScoutMainWindow with the given or default config."""
    return PlumbScoutMainWindow(config=config or create_default_config())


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

    if smoke_test:
        def _finish_smoke() -> None:
            window.close()
            app.quit()

        QTimer.singleShot(250, _finish_smoke)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
