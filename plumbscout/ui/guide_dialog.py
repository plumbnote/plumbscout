"""The in-app guide (? or F1): guided tours of the four screens, from plumbscout.guide."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..guide import TOURS, Tour


class GuideDialog(QDialog):
    """Tours on the left; one step at a time on the right. Picking a tour opens its screen."""

    def __init__(self, show_tab: Callable[[int], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("PlumbScout Guide")
        self.setObjectName("guideDialog")
        self.resize(760, 420)
        self._show_tab = show_tab
        self._tour: Tour = TOURS[0]
        self._step = 0

        self.tour_list = QListWidget()
        self.tour_list.addItems([t.title for t in TOURS])
        self.tour_list.setFixedWidth(270)
        self.tour_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tour_list.setAccessibleName("Tours")
        self.tour_list.currentRowChanged.connect(self.start_tour)

        self.position_label = QLabel()
        self.position_label.setProperty("role", "muted")
        self.title_label = QLabel()
        self.title_label.setProperty("role", "pageTitle")
        self.title_label.setWordWrap(True)
        self.text_label = QLabel()
        self.text_label.setProperty("role", "cardBody")
        self.text_label.setWordWrap(True)
        self.text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        # The same step from the command line, in a code panel (hidden when a step has none).
        self.command_box = QFrame()
        self.command_box.setProperty("subpanel", True)
        box = QVBoxLayout(self.command_box)
        box.setContentsMargins(12, 8, 12, 8)
        box.setSpacing(2)
        command_caption = QLabel("Command line")
        command_caption.setProperty("role", "muted")
        self.command_label = QLabel()
        self.command_label.setProperty("role", "mono")
        self.command_label.setWordWrap(True)
        self.command_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(command_caption)
        box.addWidget(self.command_label)

        self.back_button = QPushButton("Back")
        self.back_button.setProperty("variant", "ghost")
        self.next_button = QPushButton("Next")
        self.next_button.setProperty("variant", "primary")
        self.next_button.setDefault(True)
        self.back_button.clicked.connect(lambda: self.go(self._step - 1))
        self.next_button.clicked.connect(self._next)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.back_button)
        buttons.addWidget(self.next_button)
        step = QVBoxLayout()
        step.setContentsMargins(8, 4, 4, 0)
        step.setSpacing(8)
        step.addWidget(self.position_label)
        step.addWidget(self.title_label)
        step.addSpacing(4)
        step.addWidget(self.text_label)
        step.addSpacing(8)
        step.addWidget(self.command_box)
        step.addStretch(1)
        step.addLayout(buttons)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)
        layout.addWidget(self.tour_list)
        layout.addLayout(step, 1)
        self.tour_list.setCurrentRow(0)

    def start_tour(self, index: int) -> None:
        if not 0 <= index < len(TOURS):
            return
        if self.tour_list.currentRow() != index:  # called directly: keep the list in step
            self.tour_list.setCurrentRow(index)
            return
        self._tour = TOURS[index]
        if self._tour.tab is not None:
            self._show_tab(self._tour.tab)
        self.go(0)

    def go(self, step: int) -> None:
        self._step = max(0, min(step, len(self._tour.steps) - 1))
        current = self._tour.steps[self._step]
        self.position_label.setText(f"{self._tour.title} · step {self._step + 1} of {len(self._tour.steps)}")
        self.title_label.setText(current.title)
        self.text_label.setText(current.text)
        self.command_label.setText(f"$ {current.command}" if current.command else "")
        self.command_box.setVisible(bool(current.command))
        self.back_button.setEnabled(self._step > 0)
        last_tour = self.tour_list.currentRow() >= len(TOURS) - 1
        last_step = self._step == len(self._tour.steps) - 1
        self.next_button.setText("Close" if last_step and last_tour else "Next tour" if last_step else "Next")

    def _next(self) -> None:
        if self._step < len(self._tour.steps) - 1:
            self.go(self._step + 1)
        elif self.tour_list.currentRow() < len(TOURS) - 1:
            self.tour_list.setCurrentRow(self.tour_list.currentRow() + 1)
        else:
            self.accept()
