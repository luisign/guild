from __future__ import annotations
import logging
import sqlite3
from dataclasses import dataclass
from PySide6.QtCore import QModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from guild.i18n import tr
from guild.ui import icons, theme
from guild.ui.glass import GlassFrame

logger = logging.getLogger("guild.panels")

ROW_HEIGHT = 54
REMOVE_COLUMN = 36
EDIT_COLUMN = 30
TEXT_LEFT = 14
ROW_LIMIT = 200
SUBTITLE_ROLE = Qt.ItemDataRole.UserRole + 1
META_ROLE = Qt.ItemDataRole.UserRole + 2

@dataclass(frozen=True)
class PanelRow:
    key: object
    title: str
    subtitle: str
    url: str
    meta: str = ""

class PanelScrim(QWidget):
    pressed = Signal()

    def mousePressEvent(self, event):
        self.pressed.emit()
        event.accept()

class _RowDelegate(QStyledItemDelegate):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.hovered_row = -1
        self.edit_enabled = False

    @staticmethod
    def remove_rect(row_rect: QRect) -> QRect:
        return QRect(row_rect.right() - REMOVE_COLUMN + 4, row_rect.center().y() - 14, 28, 28)

    @staticmethod
    def edit_rect(row_rect: QRect) -> QRect:
        return _RowDelegate.remove_rect(row_rect).translated(-EDIT_COLUMN, 0)

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = index.row() == self.hovered_row
        card = option.rect.adjusted(4, 2, -4, -2)
        if selected or hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            red, green, blue = theme.OVERLAY_RGB
            painter.setBrush(QColor(red, green, blue, theme.ROW_SELECTED_ALPHA if selected else theme.ROW_HOVER_ALPHA))
            painter.drawRoundedRect(card, 8, 8)

        title = index.data(Qt.ItemDataRole.DisplayRole) or ""
        subtitle = index.data(SUBTITLE_ROLE) or ""
        meta = index.data(META_ROLE) or ""

        small = painter.font()
        small.setPixelSize(12)
        title_font = painter.font()
        title_font.setPixelSize(13)
        title_font.setWeight(title_font.Weight.Medium)

        left = card.left() + TEXT_LEFT - 4
        right = card.right() - REMOVE_COLUMN - (EDIT_COLUMN if self.edit_enabled else 0)
        meta_width = 0
        if meta:
            painter.setFont(small)
            meta_width = QFontMetrics(small).horizontalAdvance(meta)
            painter.setPen(QColor(theme.PALETTE["text_secondary"]))
            meta_rect = QRect(right - meta_width, card.top() + 8, meta_width, 18)
            painter.drawText(meta_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, meta)

        title_width = max(40, right - left - meta_width - (12 if meta else 0))
        painter.setFont(title_font)
        painter.setPen(QColor(theme.PALETTE["text"]))
        elided_title = QFontMetrics(title_font).elidedText(title, Qt.TextElideMode.ElideRight, title_width)
        painter.drawText(QRect(left, card.top() + 8, title_width, 18), Qt.AlignmentFlag.AlignVCenter, elided_title)

        painter.setFont(small)
        painter.setPen(QColor(theme.PALETTE["text_secondary"]))
        elided_subtitle = QFontMetrics(small).elidedText(subtitle, Qt.TextElideMode.ElideMiddle, right - left)
        painter.drawText(QRect(left, card.top() + 27, right - left, 18), Qt.AlignmentFlag.AlignVCenter, elided_subtitle)

        if selected or hovered:
            target = self.remove_rect(card)
            remove = icons.pixmap("close", theme.PALETTE["text_secondary"], 14)
            painter.drawPixmap(target.center().x() - 7, target.center().y() - 7, remove)
            if self.edit_enabled:
                pencil = icons.pixmap("edit", theme.PALETTE["text_secondary"], 14)
                spot = self.edit_rect(card)
                painter.drawPixmap(spot.center().x() - 7, spot.center().y() - 7, pencil)
        painter.restore()

class _RowList(QListWidget):
    open_row = Signal(int, bool)
    remove_row = Signal(int)
    edit_row = Signal(int)
    close_requested = Signal()
    search_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.delegate = _RowDelegate(self)
        self.setItemDelegate(self.delegate)
        self.setMouseTracking(True)
        self.setFrameShape(QListWidget.Shape.NoFrame)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setUniformItemSizes(True)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)

    def set_hovered(self, row: int) -> None:
        if row != self.delegate.hovered_row:
            self.delegate.hovered_row = row
            self.viewport().update()

    def mouseMoveEvent(self, event):
        index = self.indexAt(event.position().toPoint())
        self.set_hovered(index.row() if index.isValid() else -1)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.set_hovered(-1)
        super().leaveEvent(event)

    def remove_zone(self, row: int) -> QRect:
        card = self.visualRect(self.model().index(row, 0)).adjusted(4, 2, -4, -2)
        return _RowDelegate.remove_rect(card)

    def edit_zone(self, row: int) -> QRect:
        card = self.visualRect(self.model().index(row, 0)).adjusted(4, 2, -4, -2)
        return _RowDelegate.edit_rect(card)

    def mousePressEvent(self, event):
        index = self.indexAt(event.position().toPoint())
        if not index.isValid():
            super().mousePressEvent(event)
            return
        row = index.row()
        button = event.button()
        if (
            button == Qt.MouseButton.LeftButton
            and self.delegate.edit_enabled
            and self.edit_zone(row).contains(event.position().toPoint())
        ):
            self.edit_row.emit(row)
            event.accept()
            return
        if button == Qt.MouseButton.LeftButton and self.remove_zone(row).contains(event.position().toPoint()):
            self.remove_row.emit(row)
            event.accept()
            return
        if button in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self.setCurrentRow(row)
            new_page = button == Qt.MouseButton.MiddleButton or bool(
                event.modifiers() & Qt.KeyboardModifier.ControlModifier
            )
            self.open_row.emit(row, new_page)
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.close_requested.emit()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.currentRow() >= 0:
                new_page = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
                self.open_row.emit(self.currentRow(), new_page)
        elif key == Qt.Key.Key_Delete:
            if self.currentRow() >= 0:
                self.remove_row.emit(self.currentRow())
        elif key == Qt.Key.Key_F2 and self.delegate.edit_enabled:
            if self.currentRow() >= 0:
                self.edit_row.emit(self.currentRow())
        elif key == Qt.Key.Key_Up and self.currentRow() <= 0:
            self.search_requested.emit()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

class _SearchField(QLineEdit):
    close_requested = Signal()
    down_requested = Signal()
    submitted = Signal(bool)

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.close_requested.emit()
        elif key == Qt.Key.Key_Down:
            self.down_requested.emit()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.submitted.emit(bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier))
        else:
            super().keyPressEvent(event)
            return
        event.accept()

class ListPanel(GlassFrame):
    open_requested = Signal(str, bool)
    close_requested = Signal()
    closed = Signal()
    removed = Signal()

    heading = ""
    search_hint = ""
    empty_message = ""
    _unavailable_override: str | None = None
    panel_width = 460
    panel_height = 440

    @property
    def unavailable_message(self) -> str:
        if self._unavailable_override is not None:
            return self._unavailable_override
        return tr("panel.unavailable")

    def __init__(self, storage, parent=None, unavailable_message: str | None = None):
        super().__init__(parent, radius=14.0, solid=True)
        self.setObjectName("ListPanel")
        self._storage = storage
        self._unavailable_override = unavailable_message
        self._rows: list[PanelRow] = []

        self.heading_label = QLabel(self.heading)
        self.heading_label.setObjectName("PanelHeading")
        self.close_button = QToolButton()
        icons.bind(self.close_button, "close", 18)
        self.close_button.setToolTip(tr("panel.close"))
        self.close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.header_layout = QHBoxLayout()
        self.header_layout.setSpacing(4)
        self.header_layout.addWidget(self.heading_label)
        self.header_layout.addStretch(1)
        self.header_layout.addWidget(self.close_button)

        self.search = _SearchField()
        self.search.setPlaceholderText(self.search_hint)
        self.search.setClearButtonEnabled(True)

        self.list = _RowList()
        self.empty_label = QLabel()
        self.empty_label.setObjectName("PanelEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.empty_label.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(8)
        layout.addLayout(self.header_layout)
        layout.addWidget(self.search)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.empty_label, 1)

        self.close_button.clicked.connect(self.close_requested)
        self.search.close_requested.connect(self.close_requested)
        self.search.textChanged.connect(lambda _text: self.refresh())
        self.search.down_requested.connect(self._focus_list)
        self.search.submitted.connect(self._open_first_or_current)
        self.list.close_requested.connect(self.close_requested)
        self.list.search_requested.connect(self._focus_search)
        self.list.open_row.connect(self._on_open_row)
        self.list.remove_row.connect(self._on_remove_row)
        self.list.edit_row.connect(self._on_edit_row)

        self.hide()

    @property
    def rows(self) -> list[PanelRow]:
        return list(self._rows)

    def fetch(self, query: str) -> list[PanelRow]:
        raise NotImplementedError

    def delete(self, row: PanelRow) -> None:
        raise NotImplementedError

    def refresh(self) -> None:
        self._show_rows(self._safe_fetch(), self.search.text())

    def _show_rows(self, rows: list[PanelRow], query: str, keep_row: int = 0) -> None:
        self._rows = rows
        self.list.clear()
        for row in rows:
            item = QListWidgetItem(row.title)
            item.setData(SUBTITLE_ROLE, row.subtitle)
            item.setData(META_ROLE, row.meta)
            item.setToolTip(row.url)
            self.list.addItem(item)
        self.list.delegate.hovered_row = -1
        if rows:
            self.list.setCurrentRow(max(0, min(keep_row, len(rows) - 1)))
        if not self._storage.persistent:
            self.empty_label.setText(self.unavailable_message)
        elif query.strip():
            self.empty_label.setText(tr("panel.no_results"))
        else:
            self.empty_label.setText(self.empty_message)
        self.list.setVisible(bool(rows))
        self.empty_label.setVisible(not rows)
        self.rows_shown()

    def rows_shown(self) -> None:
        return None

    def open_panel(self) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.reset_state()
        self.refresh()
        self.show()
        self.raise_()
        self.search.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def reset_state(self) -> None:
        return None

    def close_panel(self) -> None:
        if self.isVisible():
            self.hide()
            self.reset_state()
            self.closed.emit()

    def fit_to(self, width: int, height: int) -> None:
        self.resize(max(260, min(self.panel_width, width)), max(200, min(self.panel_height, height)))

    def _focus_list(self) -> None:
        if self._rows:
            self.list.setFocus(Qt.FocusReason.TabFocusReason)

    def _focus_search(self) -> None:
        self.search.setFocus(Qt.FocusReason.BacktabFocusReason)

    def _open_first_or_current(self, new_page: bool) -> None:
        if self._rows:
            self._on_open_row(max(0, self.list.currentRow()), new_page)

    def _on_open_row(self, index: int, new_page: bool) -> None:
        if 0 <= index < len(self._rows):
            self.open_requested.emit(self._rows[index].url, new_page)

    def _on_edit_row(self, index: int) -> None:
        if 0 <= index < len(self._rows):
            self.edit(self._rows[index])

    def edit(self, row: PanelRow) -> None:
        return None

    def _on_remove_row(self, index: int) -> None:
        if not 0 <= index < len(self._rows):
            return
        try:
            self.delete(self._rows[index])
        except sqlite3.Error as error:
            logger.warning("Não foi possível remover o item: %s", error)
            return
        rows = self._safe_fetch()
        self._show_rows(rows, self.search.text(), keep_row=index)
        self.removed.emit()

    def _safe_fetch(self) -> list[PanelRow]:
        if not self._storage.persistent:
            return []
        try:
            return self.fetch(self.search.text())
        except sqlite3.Error as error:
            logger.warning("Não foi possível ler a lista: %s", error)
            return []

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)
