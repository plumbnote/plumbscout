"""The in-app guide (? or F1): guided tours of the four screens, from plumbscout.guide."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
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
        self.resize(720, 380)
        self._show_tab = show_tab
        self._tour: Tour = TOURS[0]
        self._step = 0

        self.tour_list = QListWidget()
        self.tour_list.addItems([t.title for t in TOURS])
        self.tour_list.setFixedWidth(230)
        self.tour_list.setAccessibleName("Tours")
        self.tour_list.currentRowChanged.connect(self.start_tour)

        self.position_label = QLabel()
        self.title_label = QLabel()
        self.title_label.setStyleSheet("font-size: 16px; font-weight: 600;")
        self.text_label = QLabel()
        self.text_label.setWordWrap(True)
        self.text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.command_label = QLabel()
        self.command_label.setWordWrap(True)
        self.command_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self.back_button = QPushButton("Back")
        self.next_button = QPushButton("Next")
        self.next_button.setDefault(True)
        self.back_button.clicked.connect(lambda: self.go(self._step - 1))
        self.next_button.clicked.connect(self._next)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.back_button)
        buttons.addWidget(self.next_button)
        step = QVBoxLayout()
        for widget in (self.position_label, self.title_label, self.text_label, self.command_label):
            step.addWidget(widget)
        step.addStretch(1)
        step.addLayout(buttons)
        layout = QHBoxLayout(self)
        layout.addWidget(self.tour_list)
        layout.addLayout(step, 1)
        self.tour_list.setCurrentRow(0)

    def start_tour(self, index: int) -> None:
        if not 0 <= index < len(TOURS):
            return
        self._tour = TOURS[index]
        if self._tour.tab is not None:
            self._show_tab(self._tour.tab)
        self.go(0)

    def go(self, step: int) -> None:
        self._step = max(0, min(step, len(self._tour.steps) - 1))
        current = self._tour.steps[self._step]
        self.position_label.setText(f"{self._tour.title} - step {self._step + 1} of {len(self._tour.steps)}")
        self.title_label.setText(current.title)
        self.text_label.setText(current.text)
        self.command_label.setText(f"Command line: {current.command}" if current.command else "")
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
