"""Keyboard-driven Command Palette dialog (Ctrl+K) for PlumbScout."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)


@dataclass(frozen=True)
class CommandEntry:
    """One executable command shown in the Command Palette."""

    id: str
    title: str
    category: str
    shortcut: str
    callback: Callable[[], None]

    def display_text(self) -> str:
        prefix = f"[{self.category}] " if self.category else ""
        suffix = f"   ({self.shortcut})" if self.shortcut else ""
        return f"{prefix}{self.title}{suffix}"

    def search_blob(self) -> str:
        return f"{self.id} {self.category} {self.title} {self.shortcut}".lower()


class CommandPaletteDialog(QDialog):
    """Quick command launcher triggered by Ctrl+K."""

    def __init__(
        self,
        commands: Sequence[CommandEntry],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._commands: List[CommandEntry] = list(commands)
        self._filtered: List[CommandEntry] = []
        self._executed_id: Optional[str] = None

        self.setWindowTitle("Command Palette")
        self.setModal(True)
        self.resize(520, 360)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        hint = QLabel("Type to filter commands — Enter to run, Esc to close", self)
        layout.addWidget(hint)

        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Search commands (e.g. scan, export, theme, history)…")
        layout.addWidget(self.search_edit)

        self.list_widget = QListWidget(self)
        layout.addWidget(self.list_widget, 1)

        self.search_edit.textChanged.connect(self.apply_filter)
        self.search_edit.returnPressed.connect(self.run_selected)
        self.list_widget.itemActivated.connect(lambda _item: self.run_selected())

        self.apply_filter("")
        self.search_edit.setFocus()

    @property
    def executed_command_id(self) -> Optional[str]:
        return self._executed_id

    def apply_filter(self, query: str) -> int:
        """Filter visible commands by whitespace-separated tokens; return match count."""
        tokens = [t for t in (query or "").strip().lower().split() if t]
        self._filtered = [
            cmd for cmd in self._commands
            if all(tok in cmd.search_blob() for tok in tokens)
        ]
        self.list_widget.clear()
        for cmd in self._filtered:
            item = QListWidgetItem(cmd.display_text())
            item.setData(Qt.ItemDataRole.UserRole, cmd.id)
            self.list_widget.addItem(item)
        if self._filtered:
            self.list_widget.setCurrentRow(0)
        return len(self._filtered)

    def run_selected(self) -> bool:
        """Execute the currently highlighted command and accept the dialog."""
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self._filtered):
            return False
        cmd = self._filtered[row]
        self._executed_id = cmd.id
        self.accept()
        cmd.callback()
        return True

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Down and self.list_widget.count() > 0:
            nxt = (self.list_widget.currentRow() + 1) % self.list_widget.count()
            self.list_widget.setCurrentRow(nxt)
            event.accept()
            return
        if key == Qt.Key.Key_Up and self.list_widget.count() > 0:
            prev = (self.list_widget.currentRow() - 1) % self.list_widget.count()
            self.list_widget.setCurrentRow(prev)
            event.accept()
            return
        super().keyPressEvent(event)
