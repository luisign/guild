from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QToolButton
from guild.i18n import tr
from guild.ui.glass import GlassFrame
from guild.ui import icons

class _FindField(QLineEdit):
    next_requested = Signal()
    previous_requested = Signal()
    close_requested = Signal()

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.close_requested.emit()
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.previous_requested.emit()
            else:
                self.next_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

class FindBar(GlassFrame):
    find_requested = Signal(str, bool)
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, radius=12.0, solid=True)
        self.setObjectName("FindBar")

        self.field = _FindField()
        self.field.setPlaceholderText(tr("find.placeholder"))
        self.field.setMinimumWidth(220)
        self.counter = QLabel("")
        self.counter.setMinimumWidth(96)
        self.counter.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.previous_button = self._button("up", tr("find.previous"))
        self.next_button = self._button("down", tr("find.next"))
        self.close_button = self._button("close", tr("find.close"))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(4)
        layout.addWidget(self.field)
        layout.addWidget(self.counter)
        layout.addWidget(self.previous_button)
        layout.addWidget(self.next_button)
        layout.addWidget(self.close_button)

        self.field.textChanged.connect(lambda text: self.find_requested.emit(text, False))
        self.field.next_requested.connect(lambda: self.find_requested.emit(self.field.text(), False))
        self.field.previous_requested.connect(lambda: self.find_requested.emit(self.field.text(), True))
        self.next_button.clicked.connect(lambda: self.find_requested.emit(self.field.text(), False))
        self.previous_button.clicked.connect(lambda: self.find_requested.emit(self.field.text(), True))
        self.field.close_requested.connect(self.close_bar)
        self.close_button.clicked.connect(self.close_bar)

        self.hide()

    @staticmethod
    def _button(icon_name: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        icons.bind(button, icon_name, 18)
        button.setToolTip(tooltip)
        button.setAutoRaise(True)
        return button

    def open_bar(self) -> None:
        self.show()
        self.raise_()
        self.field.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.field.selectAll()
        if self.field.text():
            self.find_requested.emit(self.field.text(), False)

    def close_bar(self) -> None:
        if self.isVisible():
            self.hide()
            self.closed.emit()

    def set_result(self, active: int, total: int) -> None:
        if not self.field.text():
            self.counter.setText("")
        elif total == 0:
            self.counter.setText(tr("find.none"))
        else:
            self.counter.setText(f"{active}/{total}")

    def clear_result(self) -> None:
        self.counter.setText("")
