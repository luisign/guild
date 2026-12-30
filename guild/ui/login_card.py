from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout
from guild.core.login_controller import FAILED, SAVE, UNAVAILABLE, UPDATE, Offer
from guild.core.logins import site_of
from guild.i18n import tr
from guild.ui import icons
from guild.ui.glass import GlassFrame

MAX_WIDTH = 400
MIN_WIDTH = 240

_MESSAGES = {
    SAVE: "login.save",
    UPDATE: "login.update",
    UNAVAILABLE: "login.unavailable",
    FAILED: "login.failed",
}
_CONFIRM = {SAVE: "login.confirm_save", UPDATE: "login.confirm_update"}

class LoginCard(GlassFrame):
    accepted = Signal()
    declined = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, radius=12.0, solid=True)
        self.setObjectName("LoginCard")

        self.message = QLabel()
        self.message.setObjectName("PermissionMessage")
        self.message.setWordWrap(True)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.close_button = QToolButton()
        icons.bind(self.close_button, "close", 16)
        self.close_button.setFixedSize(24, 24)
        self.close_button.setToolTip(tr("login.close_tip"))
        self.close_button.setAutoRaise(True)
        self.decline_button = QPushButton(tr("login.not_now"))
        self.decline_button.setObjectName("PermissionBlock")
        self.accept_button = QPushButton()
        self.accept_button.setObjectName("PermissionAllow")
        for button in (self.decline_button, self.accept_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)

        self._top = top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.message, 1, Qt.AlignmentFlag.AlignTop)
        top.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignTop)
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        bottom.addStretch(1)
        bottom.addWidget(self.decline_button)
        bottom.addWidget(self.accept_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 8, 10)
        layout.setSpacing(8)
        layout.addLayout(top)
        layout.addLayout(bottom)

        self.accept_button.clicked.connect(self.accepted)
        self.decline_button.clicked.connect(self.declined)
        self.close_button.clicked.connect(self.declined)

        self.hide()

    def show_offer(self, offer: Offer) -> None:
        self.message.setText(
            tr(_MESSAGES[offer.kind], site=_escape(site_of(offer.origin)), username=_escape(offer.username))
        )
        confirm = offer.kind in _CONFIRM
        self.decline_button.setVisible(confirm)
        self.accept_button.setText(tr(_CONFIRM[offer.kind]) if confirm else tr("login.ok"))

    def fit_to(self, available: int) -> None:
        width = max(MIN_WIDTH, min(MAX_WIDTH, available))
        margins = self.layout().contentsMargins()
        inner = width - self._pad * 2 - margins.left() - margins.right()
        text_width = inner - self.close_button.width() - self._top.spacing()
        top = max(self.message.heightForWidth(text_width), self.close_button.height())
        body = top + self.layout().spacing() + self.accept_button.sizeHint().height()
        self.setFixedWidth(width)
        self.setFixedHeight(body + margins.top() + margins.bottom() + self._pad * 2 + self._shadow_dy)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.declined.emit()
            event.accept()
            return
        super().keyPressEvent(event)

def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
