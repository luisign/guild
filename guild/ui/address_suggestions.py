from __future__ import annotations
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QWidget

from guild.ui import theme
from guild.ui.glass import GlassFrame

ROW_HEIGHT = 32
TEXT_LEFT = 12
PADDING = 4

class _Rows(QWidget):
    row_pressed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries: list[str] = []
        self.current = -1
        self.hovered = -1
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        theme.notifier.changed.connect(self.update)

    def row_at(self, y: int) -> int:
        row = y // ROW_HEIGHT
        return row if 0 <= row < len(self.entries) else -1

    def row_rect(self, row: int) -> QRect:
        return QRect(0, row * ROW_HEIGHT, self.width(), ROW_HEIGHT).adjusted(2, 1, -2, -1)

    def text_area(self, row: int) -> QRect:
        return self.row_rect(row).adjusted(TEXT_LEFT - 2, 0, -TEXT_LEFT + 2, 0)

    def text_font(self):
        font = self.font()
        font.setPixelSize(14)
        return font

    def display_text(self, row: int) -> str:
        metrics = QFontMetrics(self.text_font())
        return metrics.elidedText(self.entries[row], Qt.TextElideMode.ElideRight, self.text_area(row).width())

    def mouseMoveEvent(self, event):
        row = self.row_at(int(event.position().y()))
        if row != self.hovered:
            self.hovered = row
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self.hovered != -1:
            self.hovered = -1
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            row = self.row_at(int(event.position().y()))
            if row != -1:
                self.row_pressed.emit(row)
        event.accept()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self.text_font())
        red, green, blue = theme.OVERLAY_RGB
        for row in range(len(self.entries)):
            card = self.row_rect(row)
            if row == self.current or row == self.hovered:
                alpha = theme.ROW_SELECTED_ALPHA if row == self.current else theme.ROW_HOVER_ALPHA
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(red, green, blue, alpha))
                painter.drawRoundedRect(card, 8, 8)
            painter.setPen(QColor(theme.PALETTE["text"]))
            painter.drawText(
                self.text_area(row), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.display_text(row)
            )
        painter.end()

class AddressSuggestions(GlassFrame):
    chosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent, radius=12.0, solid=True)
        self.setObjectName("AddressSuggestions")
        self._rows = _Rows(self)
        self._rows.row_pressed.connect(self._on_row_pressed)
        self.hide()

    @property
    def entries(self) -> list[str]:
        return list(self._rows.entries)

    @property
    def current_row(self) -> int:
        return self._rows.current

    def current_text(self) -> str | None:
        row = self._rows.current
        return self._rows.entries[row] if 0 <= row < len(self._rows.entries) else None

    def set_entries(self, entries: list[str]) -> None:
        self._rows.entries = list(entries)
        self._rows.current = -1
        self._rows.hovered = -1
        self._rows.update()

    def step(self, delta: int) -> None:
        total = len(self._rows.entries)
        if total == 0:
            return
        position = (self._rows.current + 1 + delta) % (total + 1)
        self._rows.current = position - 1
        self._rows.update()

    def fit_to(self, width: int) -> None:
        margins = self.contentsMargins()
        rows = len(self._rows.entries)
        inner = ROW_HEIGHT * rows
        self.setFixedWidth(width + self._pad * 2)
        self.setFixedHeight(inner + PADDING * 2 + margins.top() + margins.bottom())
        self._rows.setGeometry(
            margins.left(), margins.top() + PADDING, width + self._pad * 2 - margins.left() - margins.right(), inner
        )

    def row_rect(self, row: int) -> QRect:
        return self._rows.row_rect(row).translated(self._rows.pos())

    def _on_row_pressed(self, row: int) -> None:
        self._rows.current = row
        self._rows.update()
        self.chosen.emit(self._rows.entries[row])
