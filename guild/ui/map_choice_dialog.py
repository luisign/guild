from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout
from guild.i18n import tr
from guild.ui.glass import GlassFrame

MAX_WIDTH = 460
MIN_WIDTH = 320

ASK = "ask"
NOTICE = "notice"

class MapChoiceDialog(GlassFrame):
    save_requested = Signal()
    discard_requested = Signal()
    dismissed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, radius=14.0, solid=True)
        self.setObjectName("MapChoiceDialog")
        self._state = NOTICE

        self.title = QLabel()
        self.title.setObjectName("CollectionTitle")
        self.title.setWordWrap(True)
        self.body = QLabel()
        self.body.setObjectName("CollectionBody")
        self.body.setWordWrap(True)
        for label in (self.title, self.body):
            label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.cancel_button = QPushButton(tr("collections.cancel"))
        self.discard_button = QPushButton(tr("collections.discard"))
        self.save_button = QPushButton()
        self.save_button.setObjectName("CollectionConfirm")
        for button in (self.cancel_button, self.discard_button, self.save_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.discard_button)
        buttons.addWidget(self.save_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(self.title)
        layout.addWidget(self.body)
        layout.addSpacing(4)
        layout.addLayout(buttons)

        self.cancel_button.clicked.connect(self.dismissed)
        self.discard_button.clicked.connect(self.discard_requested)
        self.save_button.clicked.connect(self._on_save_clicked)
        self.show_notice("", "")
        self.hide()

    @property
    def state(self) -> str:
        return self._state

    def show_ask(self, title: str, body: str, save_text: str) -> None:
        self._state = ASK
        self.title.setText(title)
        self.body.setText(body)
        self.cancel_button.setText(tr("collections.cancel"))
        self.save_button.setText(save_text)
        self.save_button.setEnabled(True)
        self.discard_button.show()
        self.save_button.show()

    def show_notice(self, title: str, body: str) -> None:
        self._state = NOTICE
        self.title.setText(title)
        self.body.setText(body)
        self.cancel_button.setText(tr("collections.close"))
        self.discard_button.hide()
        self.save_button.hide()

    def fit_to(self, available: int) -> None:
        width = max(MIN_WIDTH, min(MAX_WIDTH, available))
        margins = self.layout().contentsMargins()
        inner = width - self._pad * 2 - margins.left() - margins.right()
        spacing = self.layout().spacing()
        height = self.title.heightForWidth(inner) + spacing + self.body.heightForWidth(inner)
        height += 4 + spacing + self.cancel_button.sizeHint().height()
        self.setFixedWidth(width)
        self.setFixedHeight(height + margins.top() + margins.bottom() + self._pad * 2 + self._shadow_dy)

    def focus_default(self) -> None:
        self.cancel_button.setFocus()

    def _on_save_clicked(self) -> None:
        self.save_button.setEnabled(False)
        self.save_requested.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.dismissed.emit()
            event.accept()
            return
        super().keyPressEvent(event)
