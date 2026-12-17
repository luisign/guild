from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QWidget

from guild.ui import theme

SHADOW_LAYERS = 7

class GlassFrame(QFrame):
    def __init__(self, parent=None, radius: float = 14.0):
        super().__init__(parent)
        self._radius = radius
        self._effects = theme.effects_enabled()
        self._pad = SHADOW_LAYERS + 1 if self._effects else 1
        self._shadow_dy = 3 if self._effects else 0
        self.setContentsMargins(self._pad, self._pad, self._pad, self._pad + self._shadow_dy)
        self.backdrop = None

    def enable_backdrop(self, source: QWidget) -> None:
        from guild.ui.backdrop import BackdropBlur, blur_enabled

        if not blur_enabled():
            return
        self.backdrop = BackdropBlur(self, source)
        self.backdrop.updated.connect(self.update)

    def showEvent(self, event):
        super().showEvent(event)
        if self.backdrop is not None:
            self.backdrop.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        if self.backdrop is not None:
            self.backdrop.stop()

    def _body(self) -> QRectF:
        return QRectF(self.contentsRect()).adjusted(0.5, 0.5, -0.5, -0.5)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = self._body()
        if not self._effects:
            self._paint_flat(painter, body)
        else:
            self._paint_glass(painter, body)
        painter.end()

    def _paint_flat(self, painter: QPainter, body: QRectF) -> None:
        painter.setBrush(QColor(theme.PALETTE["surface"]))
        painter.setPen(QPen(QColor(theme.PALETTE["border"]), 1))
        painter.drawRoundedRect(body, self._radius, self._radius)

    def _paint_glass(self, painter: QPainter, body: QRectF) -> None:
        r = self._radius
        sr, sg, sb = theme.SHADOW_RGB
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(SHADOW_LAYERS, 0, -1):
            spread = i
            alpha = int(theme.SHADOW_ALPHA * (SHADOW_LAYERS - i + 1) / SHADOW_LAYERS / 2.2)
            painter.setBrush(QColor(sr, sg, sb, alpha))
            rect = body.adjusted(-spread, -spread, spread, spread).translated(0, self._shadow_dy)
            painter.drawRoundedRect(rect, r + spread, r + spread)

        blurred = self.backdrop is not None and self.backdrop.image is not None
        if blurred:
            clip = QPainterPath()
            clip.addRoundedRect(body, r, r)
            painter.save()
            painter.setClipPath(clip)
            painter.drawImage(body, self.backdrop.image)
            painter.restore()

        top_alpha, bottom_alpha = (200, 150) if blurred else (theme.GLASS_TOP_ALPHA, theme.GLASS_ALPHA)
        fill = QLinearGradient(body.topLeft(), body.bottomLeft())
        fill.setColorAt(0.0, QColor(255, 255, 255, top_alpha))
        fill.setColorAt(1.0, QColor(255, 255, 255, bottom_alpha))
        painter.setBrush(fill)
        painter.setPen(QPen(QColor(sr, sg, sb, 26), 1))
        painter.drawRoundedRect(body, r, r)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        highlight = QPainterPath()
        inner = body.adjusted(1, 1, -1, -1)
        highlight.moveTo(inner.left() + r, inner.top())
        highlight.lineTo(inner.right() - r, inner.top())
        painter.setPen(QPen(QColor(255, 255, 255, 230), 1))
        painter.drawPath(highlight)
