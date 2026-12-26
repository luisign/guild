from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout
from guild.core.map_collections import MAX_COLLECTIONS
from guild.i18n import tr
from guild.ui import icons
from guild.ui.download_toast import ElidedLabel
from guild.ui.glass import GlassFrame

WIDTH = 190

class CollectionsMenu(GlassFrame):
    save_requested = Signal()
    save_as_requested = Signal()
    collections_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, radius=12.0, solid=True)
        self.setObjectName("CollectionsMenu")
        self.name_label = ElidedLabel()
        self.name_label.setObjectName("CollectionsMenuName")
        self.status_label = QLabel(tr("collections.modified"))
        self.status_label.setObjectName("CollectionsMenuStatus")
        for label in (self.name_label, self.status_label):
            label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.save_button = self._button("save", tr("collections.save"))
        self.save_as_button = self._button("save", tr("collections.save_map"))
        self.collections_button = self._button("collection", tr("collections.title"))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(2)
        layout.addWidget(self.name_label)
        layout.addWidget(self.status_label)
        layout.addSpacing(4)
        layout.addWidget(self.save_button)
        layout.addWidget(self.save_as_button)
        layout.addWidget(self.collections_button)

        self.save_button.clicked.connect(self.save_requested)
        self.save_as_button.clicked.connect(self.save_as_requested)
        self.collections_button.clicked.connect(self.collections_requested)
        self.setFixedWidth(WIDTH)
        self.hide()

    @staticmethod
    def _button(icon_name: str, text: str) -> QPushButton:
        button = QPushButton(text)
        icons.bind(button, icon_name, 16)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setAutoDefault(False)
        return button

    def show_state(self, name: str | None, unsaved: bool, count: int, available: bool) -> None:
        shown = tr("collections.unsaved_map") if name is None else name
        self.name_label.set_full_text(shown)
        self.name_label.setToolTip(shown)
        self.status_label.setVisible(name is not None and unsaved)
        self.save_button.setVisible(name is not None and unsaved)
        self.save_button.setEnabled(available)
        self.save_as_button.setText(tr("collections.save_map") if name is None else tr("collections.save_as"))
        self.save_as_button.setEnabled(available)
        self.collections_button.setText(tr("collections.title_count", count=count, limit=MAX_COLLECTIONS))
        self.fit()

    def fit(self) -> None:
        self.layout().invalidate()
        height = self.layout().sizeHint().height() + self._pad * 2 + self._shadow_dy
        self.setFixedHeight(height)
