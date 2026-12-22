from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout
from guild.core.permissions import ALLOW, BLOCK, DISMISS
from guild.i18n import tr
from guild.ui.glass import GlassFrame
from guild.ui import icons

MAX_WIDTH = 400
MIN_WIDTH = 240

class PermissionPopover(GlassFrame):
    decided = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent, radius=12.0, solid=True)
        self.setObjectName("PermissionPopover")

        self.message = QLabel()
        self.message.setObjectName("PermissionMessage")
        self.message.setWordWrap(True)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.more = QLabel()
        self.more.setObjectName("PermissionMore")
        self.more.hide()
        self.close_button = QToolButton()
        icons.bind(self.close_button, "close", 16)
        self.close_button.setFixedSize(24, 24)
        self.close_button.setToolTip(tr("permission.close_tip"))
        self.close_button.setAutoRaise(True)
        self.block_button = QPushButton(tr("permission.block"))
        self.block_button.setObjectName("PermissionBlock")
        self.allow_button = QPushButton(tr("permission.allow"))
        self.allow_button.setObjectName("PermissionAllow")
        for button in (self.block_button, self.allow_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)

        self._top = top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.message, 1, Qt.AlignmentFlag.AlignTop)
        top.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignTop)
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        bottom.addWidget(self.more)
        bottom.addStretch(1)
        bottom.addWidget(self.block_button)
        bottom.addWidget(self.allow_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 8, 10)
        layout.setSpacing(8)
        layout.addLayout(top)
        layout.addLayout(bottom)

        self.allow_button.clicked.connect(lambda: self.decided.emit(ALLOW))
        self.block_button.clicked.connect(lambda: self.decided.emit(BLOCK))
        self.close_button.clicked.connect(lambda: self.decided.emit(DISMISS))

        self.hide()

    def show_request(self, origin: str, phrase: str, more: int = 0) -> None:
        self.message.setText(tr("permission.message", origin=_escape(origin), phrase=_escape(phrase)))
        self.more.setVisible(more > 0)
        self.more.setText(tr("permission.more_one") if more == 1 else tr("permission.more_many", count=more))

    def fit_to(self, available: int) -> None:
        width = max(MIN_WIDTH, min(MAX_WIDTH, available))
        margins = self.layout().contentsMargins()
        inner = width - self._pad * 2 - margins.left() - margins.right()
        text_width = inner - self.close_button.width() - self._top.spacing()
        top = max(self.message.heightForWidth(text_width), self.close_button.height())
        body = top + self.layout().spacing() + self.allow_button.sizeHint().height()
        self.setFixedWidth(width)
        self.setFixedHeight(body + margins.top() + margins.bottom() + self._pad * 2 + self._shadow_dy)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.decided.emit(DISMISS)
            event.accept()
            return
        super().keyPressEvent(event)

def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
