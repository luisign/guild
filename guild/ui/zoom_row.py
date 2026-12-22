from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QWidget
from guild.i18n import tr

class ZoomRow(QWidget):
    zoom_out_requested = Signal()
    zoom_in_requested = Signal()
    reset_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ZoomRow")
        self.label = QLabel(tr("menu.zoom"))
        self.label.setObjectName("ZoomRowLabel")
        self.out_button = self._button("\u2212", tr("zoom.out"))
        self.value = QToolButton()
        self.value.setObjectName("ZoomRowValue")
        self.value.setToolTip(tr("zoom.reset"))
        self.value.setAccessibleName(tr("zoom.reset"))
        self.value.setCursor(Qt.CursorShape.PointingHandCursor)
        self.in_button = self._button("+", tr("zoom.in"))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 2, 8, 2)
        layout.setSpacing(2)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.out_button)
        layout.addWidget(self.value)
        layout.addWidget(self.in_button)
        self.out_button.clicked.connect(self.zoom_out_requested)
        self.in_button.clicked.connect(self.zoom_in_requested)
        self.value.clicked.connect(self.reset_requested)
        self.set_percent(100)

    @staticmethod
    def _button(text: str, tip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("ZoomRowStep")
        button.setText(text)
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    def set_percent(self, percent: int) -> None:
        self.value.setText(f"{percent}%")

    def set_steps_enabled(self, can_zoom_out: bool, can_zoom_in: bool) -> None:
        self.out_button.setEnabled(can_zoom_out)
        self.in_button.setEnabled(can_zoom_in)
        self.value.setEnabled(can_zoom_out or can_zoom_in)
