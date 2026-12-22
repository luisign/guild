from __future__ import annotations
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame
from guild.ui import theme

SHADOW_LAYERS = 7

class GlassFrame(QFrame):
    def __init__(self, parent=None, radius: float = 14.0, solid: bool = False):
        super().__init__(parent)
        self._radius = radius
        self._solid = solid
        self._effects = theme.effects_enabled()
        theme.notifier.changed.connect(self.update)
        self._pad = SHADOW_LAYERS + 1 if self._effects else 1
        self._shadow_dy = 3 if self._effects else 0
        self.setContentsMargins(self._pad, self._pad, self._pad, self._pad + self._shadow_dy)

    def _body(self) -> QRectF:
        return QRectF(self.contentsRect()).adjusted(0.5, 0.5, -0.5, -0.5)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = self._body()
        if not self._effects:
            self._paint_flat(painter, body)
        elif self._solid:
            self._paint_panel(painter, body)
        else:
            self._paint_glass(painter, body)
        painter.end()

    def _paint_flat(self, painter: QPainter, body: QRectF) -> None:
        painter.setBrush(QColor(theme.PALETTE["surface"]))
        painter.setPen(QPen(QColor(theme.PALETTE["border"]), 1))
        painter.drawRoundedRect(body, self._radius, self._radius)

    def _paint_shadow(self, painter: QPainter, body: QRectF) -> None:
        r = self._radius
        sr, sg, sb = theme.SHADOW_RGB
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(SHADOW_LAYERS, 0, -1):
            spread = i
            alpha = int(theme.SHADOW_ALPHA * (SHADOW_LAYERS - i + 1) / SHADOW_LAYERS / 2.2)
            painter.setBrush(QColor(sr, sg, sb, alpha))
            rect = body.adjusted(-spread, -spread, spread, spread).translated(0, self._shadow_dy)
            painter.drawRoundedRect(rect, r + spread, r + spread)

    def _paint_panel(self, painter: QPainter, body: QRectF) -> None:
        self._paint_shadow(painter, body)
        painter.setBrush(QColor(theme.PALETTE["surface"]))
        painter.setPen(QPen(QColor(theme.PALETTE["border_strong"]), 1))
        painter.drawRoundedRect(body, self._radius, self._radius)

    def _paint_glass(self, painter: QPainter, body: QRectF) -> None:
        r = self._radius
        gr, gg, gb = theme.GLASS_RGB
        self._paint_shadow(painter, body)

        fill = QLinearGradient(body.topLeft(), body.bottomLeft())
        fill.setColorAt(0.0, QColor(gr, gg, gb, theme.GLASS_TOP_ALPHA))
        fill.setColorAt(1.0, QColor(gr, gg, gb, theme.GLASS_ALPHA))
        painter.setBrush(fill)
        painter.setPen(QPen(QColor(*theme.GLASS_EDGE), 1))
        painter.drawRoundedRect(body, r, r)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        highlight = QPainterPath()
        inner = body.adjusted(1, 1, -1, -1)
        highlight.moveTo(inner.left() + r, inner.top())
        highlight.lineTo(inner.right() - r, inner.top())
        painter.setPen(QPen(QColor(*theme.GLASS_HIGHLIGHT), 1))
        painter.drawPath(highlight)
