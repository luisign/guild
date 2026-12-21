from __future__ import annotations
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QToolButton
from guild.i18n import tr
from guild.ui import theme

DOT_SIZE = 8.0
DOT_MARGIN = 2.0
class MapButton(QToolButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._unseen = False
        self.setToolTip(tr("map_button.tip"))

    @staticmethod
    def tooltip_text(unseen: bool) -> str:
        if unseen:
            return tr("map_button.tip") + "\n" + tr("map_button.unseen")
        return tr("map_button.tip")

    @property
    def unseen(self) -> bool:
        return self._unseen

    def set_unseen(self, value: bool) -> None:
        if value == self._unseen:
            return
        self._unseen = value
        self.setToolTip(self.tooltip_text(value))
        self.update()

    def dot_rect(self) -> QRectF:
        return QRectF(self.width() - DOT_SIZE - DOT_MARGIN, DOT_MARGIN, DOT_SIZE, DOT_SIZE)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self._unseen:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(theme.PALETTE["surface"]), 1.5))
        painter.setBrush(QColor(theme.PALETTE["accent"]))
        painter.drawEllipse(self.dot_rect())
        painter.end()
