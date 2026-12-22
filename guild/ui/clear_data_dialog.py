from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout
from guild.i18n import tr
from guild.ui.glass import GlassFrame

MAX_WIDTH = 440
MIN_WIDTH = 300

CONFIRM = "confirm"
DONE = "done"
FAILED = "failed"

class ClearDataDialog(GlassFrame):
    confirmed = Signal()
    dismissed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, radius=14.0, solid=True)
        self.setObjectName("ClearDataDialog")
        self._state = CONFIRM

        self.title = QLabel(tr("clear.title"))
        self.title.setObjectName("ClearDataTitle")
        self.body = QLabel(tr("clear.body"))
        self.body.setObjectName("ClearDataBody")
        self.body.setWordWrap(True)
        self.note = QLabel(tr("clear.note"))
        self.note.setObjectName("ClearDataNote")
        self.note.setWordWrap(True)
        for label in (self.title, self.body, self.note):
            label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.cancel_button = QPushButton(tr("clear.cancel"))
        self.confirm_button = QPushButton(tr("clear.confirm"))
        self.confirm_button.setObjectName("ClearDataConfirm")
        for button in (self.cancel_button, self.confirm_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.confirm_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(self.title)
        layout.addWidget(self.body)
        layout.addWidget(self.note)
        layout.addSpacing(4)
        layout.addLayout(buttons)

        self.cancel_button.clicked.connect(self.dismissed)
        self.confirm_button.clicked.connect(self._on_confirm_clicked)
        self.hide()

    @property
    def state(self) -> str:
        return self._state

    def show_confirmation(self) -> None:
        self._state = CONFIRM
        self.title.setText(tr("clear.title"))
        self.body.setText(tr("clear.body"))
        self.note.show()
        self.cancel_button.setText(tr("clear.cancel"))
        self.confirm_button.show()
        self.confirm_button.setEnabled(True)

    def show_result(self, failed: list[str]) -> None:
        self.note.hide()
        self.confirm_button.hide()
        self.cancel_button.setText(tr("clear.close"))
        if failed:
            self._state = FAILED
            self.title.setText(tr("clear.failed_title"))
            items = ", ".join(tr(f"clear.item.{name}") for name in failed)
            self.body.setText(tr("clear.failed_body", items=items))
        else:
            self._state = DONE
            self.title.setText(tr("clear.done_title"))
            self.body.setText(tr("clear.done_body"))

    def fit_to(self, available: int) -> None:
        width = max(MIN_WIDTH, min(MAX_WIDTH, available))
        margins = self.layout().contentsMargins()
        inner = width - self._pad * 2 - margins.left() - margins.right()
        spacing = self.layout().spacing()
        height = self.title.sizeHint().height() + spacing + self.body.heightForWidth(inner)
        if self.note.isVisibleTo(self):
            height += spacing + self.note.heightForWidth(inner)
        height += 4 + spacing + self.confirm_button.sizeHint().height()
        self.setFixedWidth(width)
        self.setFixedHeight(height + margins.top() + margins.bottom() + self._pad * 2 + self._shadow_dy)

    def focus_default(self) -> None:
        self.cancel_button.setFocus()

    def _on_confirm_clicked(self) -> None:
        self.confirm_button.setEnabled(False)
        self.confirmed.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.dismissed.emit()
            event.accept()
            return
        super().keyPressEvent(event)
