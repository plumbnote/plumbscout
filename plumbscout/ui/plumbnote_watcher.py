"""Live file-watcher for PlumbCenter shared providers.json and settings.json."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

from ..providers import (
    NO_AI_LABEL,
    default_providers_path,
    default_settings_path,
    load_theme_preference,
    sync_provider_summary,
)


class PlumbnoteSyncWatcher(QObject):
    """Watches ~/.plumbnote for live provider and theme changes from PlumbCenter."""

    providersUpdated = Signal(dict)
    themeUpdated = Signal(str)

    def __init__(
        self,
        providers_path: Optional[str | Path] = None,
        settings_path: Optional[str | Path] = None,
        *,
        debounce_ms: int = 100,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.providers_path = Path(providers_path) if providers_path is not None else default_providers_path()
        self.settings_path = Path(settings_path) if settings_path is not None else default_settings_path()
        self._last_providers_summary: Optional[Dict[str, Any]] = None
        self._last_theme: Optional[str] = None

        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._schedule_reload)
        self._watcher.directoryChanged.connect(self._schedule_reload)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(max(10, int(debounce_ms)))
        self._debounce.timeout.connect(self.refresh_now)

        self._register_paths()

    def _register_paths(self) -> None:
        """Attach QFileSystemWatcher to existing parent directories and target files."""
        watched_dirs = set(self._watcher.directories())
        watched_files = set(self._watcher.files())
        for target in (self.providers_path, self.settings_path):
            parent_dir = target.parent
            if parent_dir.is_dir():
                parent_str = str(parent_dir)
                if parent_str not in watched_dirs:
                    self._watcher.addPath(parent_str)
                    watched_dirs.add(parent_str)
            if target.is_file():
                target_str = str(target)
                if target_str not in watched_files:
                    self._watcher.addPath(target_str)
                    watched_files.add(target_str)

    def _schedule_reload(self, _changed_path: str = "") -> None:
        # Re-register in case an atomic os.replace swapped the inode/file
        self._register_paths()
        self._debounce.start()

    def refresh_now(self, *, force: bool = False) -> None:
        """Reload providers.json and settings.json and emit signals if changed."""
        self._register_paths()
        try:
            summary = sync_provider_summary(self.providers_path)
        except Exception:
            summary = {
                "path": str(self.providers_path),
                "found": False,
                "enabled_ids": [],
                "active": None,
                "label": NO_AI_LABEL,
            }
        if force or summary != self._last_providers_summary:
            self._last_providers_summary = summary
            self.providersUpdated.emit(summary)

        try:
            theme = load_theme_preference(self.settings_path)
        except Exception:
            theme = "dark"
        if force or theme != self._last_theme:
            self._last_theme = theme
            self.themeUpdated.emit(theme)

    def stop(self) -> None:
        """Stop timers and detach all watched paths."""
        self._debounce.stop()
        files = self._watcher.files()
        if files:
            self._watcher.removePaths(files)
        dirs = self._watcher.directories()
        if dirs:
            self._watcher.removePaths(dirs)
