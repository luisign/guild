from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout
from guild.core.map_collections import MAX_NAME_LENGTH, clean_name, name_key
from guild.i18n import tr
from guild.ui.glass import GlassFrame

MAX_WIDTH = 400
MIN_WIDTH = 300
ERROR_HEIGHT = 18

class CollectionNameDialog(GlassFrame):
    confirmed = Signal(str)
    dismissed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, radius=14.0, solid=True)
        self.setObjectName("CollectionNameDialog")
        self._taken: set[str] = set()

        self.title = QLabel()
        self.title.setObjectName("CollectionTitle")
        self.field = QLineEdit()
        self.field.setObjectName("CollectionName")
        self.field.setMaxLength(MAX_NAME_LENGTH)
        self.field.setPlaceholderText(tr("collections.name.placeholder"))
        self.error = QLabel()
        self.error.setObjectName("CollectionError")
        self.error.setFixedHeight(ERROR_HEIGHT)
        self.cancel_button = QPushButton(tr("collections.cancel"))
        self.confirm_button = QPushButton()
        self.confirm_button.setObjectName("CollectionConfirm")
        for button in (self.cancel_button, self.confirm_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.confirm_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 16, 14)
        layout.setSpacing(10)
        layout.addWidget(self.title)
        layout.addWidget(self.field)
        layout.addWidget(self.error)
        layout.addLayout(buttons)

        self.field.textChanged.connect(lambda _text: self._sync())
        self.cancel_button.clicked.connect(self.dismissed)
        self.confirm_button.clicked.connect(self._confirm)
        self.prepare("", "", "")
        self.hide()

    @property
    def name(self) -> str:
        return clean_name(self.field.text())

    def prepare(self, title: str, confirm_text: str, initial: str, taken: set[str] | None = None) -> None:
        self._taken = set(taken or ())
        self.title.setText(title)
        self.confirm_button.setText(confirm_text)
        self.field.blockSignals(True)
        self.field.setText(initial)
        self.field.blockSignals(False)
        self._sync()

    def show_error(self, text: str) -> None:
        self.error.setText(text)
        self.confirm_button.setEnabled(False)

    def _sync(self) -> None:
        name = self.name
        taken = bool(name) and name_key(name) in self._taken
        self.error.setText(tr("collections.error.taken") if taken else "")
        self.confirm_button.setEnabled(bool(name) and not taken)

    def _confirm(self) -> None:
        if self.confirm_button.isEnabled():
            self.confirmed.emit(self.name)

    def fit_to(self, available: int) -> None:
        width = max(MIN_WIDTH, min(MAX_WIDTH, available))
        margins = self.layout().contentsMargins()
        spacing = self.layout().spacing()
        height = self.title.sizeHint().height() + spacing + self.field.sizeHint().height()
        height += spacing + ERROR_HEIGHT + spacing + self.confirm_button.sizeHint().height()
        self.setFixedWidth(width)
        self.setFixedHeight(height + margins.top() + margins.bottom() + self._pad * 2 + self._shadow_dy)

    def focus_default(self) -> None:
        self.field.setFocus()
        self.field.selectAll()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.dismissed.emit()
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.focusWidget() is self.cancel_button:
                self.dismissed.emit()
            else:
                self._confirm()
            event.accept()
            return
        super().keyPressEvent(event)
