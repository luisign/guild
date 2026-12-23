from __future__ import annotations
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QSizePolicy, QToolButton, QVBoxLayout, QWidget
from guild.core.downloads import DownloadItem, DownloadState, format_size
from guild.i18n import tr
from guild.ui.glass import GlassFrame
from guild.ui import icons

MAX_WIDTH = 360
MIN_WIDTH = 240
MAX_ROWS = 3
ROW_HEIGHT = 44
ROW_SPACING = 8
NAME_HEIGHT = 18
STATUS_HEIGHT = 16
BAR_HEIGHT = 4
MORE_HEIGHT = 16
BAR_STEPS = 1000
DONE_MS = 6000
CANCELLED_MS = 3000
FAILED_MS = 10000

class ElidedLabel(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._full = ""
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    @property
    def full_text(self) -> str:
        return self._full

    def set_full_text(self, text: str) -> None:
        self._full = text
        self._elide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        self.setText(self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideMiddle, max(0, self.width())))

def status_text(item: DownloadItem) -> str:
    if item.note and item.state is not DownloadState.FAILED:
        return item.note
    if item.state is DownloadState.ACTIVE:
        if item.received <= 0:
            return tr("download.starting")
        if item.total > 0:
            percent = int(min(1.0, item.received / item.total) * 100)
            return tr("download.progress", received=format_size(item.received), total=format_size(item.total), percent=percent)
        return format_size(item.received)
    if item.state is DownloadState.DONE:
        place = item.folder.name or str(item.folder)
        return tr("download.done", size=format_size(item.total), place=place)
    if item.state is DownloadState.CANCELLED:
        return tr("download.cancelled")
    return tr("download.failed", reason=item.failure)

class DownloadRow(QWidget):
    dismissed = Signal(object)

    def __init__(self, item: DownloadItem, expiry: dict[DownloadState, int], parent=None):
        super().__init__(parent)
        self.item = item
        self._expiry = expiry
        self.setFixedHeight(ROW_HEIGHT)

        self.name = ElidedLabel()
        self.name.setObjectName("DownloadName")
        self.name.setFixedHeight(NAME_HEIGHT)
        self.status = ElidedLabel()
        self.status.setObjectName("DownloadStatus")
        self.status.setFixedHeight(STATUS_HEIGHT)
        self.bar = QProgressBar()
        self.bar.setObjectName("DownloadBar")
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(BAR_HEIGHT)
        self.bar.setRange(0, BAR_STEPS)
        self.button = QToolButton()
        icons.bind(self.button, "close", 16)
        self.button.setFixedSize(24, 24)
        self.button.setAutoRaise(True)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)

        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(3)
        column.addWidget(self.name)
        column.addWidget(self.status)
        column.addWidget(self.bar)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(column, 1)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignTop)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self.dismissed.emit(self))
        self.button.clicked.connect(self._on_button)
        self.refresh()

    @property
    def expiring(self) -> bool:
        return self._timer.isActive()

    def refresh(self) -> None:
        item = self.item
        self.name.set_full_text(item.name)
        self.status.set_full_text(status_text(item))
        self.setToolTip(str(item.path))
        if item.active:
            self.button.setVisible(item.cancellable)
            self.button.setToolTip(tr("download.cancel_tip"))
            self.bar.setVisible(True)
            if item.progress is None:
                self.bar.setRange(0, 0)
            else:
                self.bar.setRange(0, BAR_STEPS)
                self.bar.setValue(int(item.progress * BAR_STEPS))
        else:
            self.button.setVisible(True)
            self.button.setToolTip(tr("download.dismiss_tip"))
            self.bar.setVisible(False)
            if not self._timer.isActive():
                self._timer.start(self._expiry[item.state])
        self.status.setProperty("state", item.state.value)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def _on_button(self) -> None:
        if self.item.active:
            self.item.cancel()
        else:
            self.dismissed.emit(self)

class DownloadToast(GlassFrame):
    changed = Signal()

    def __init__(self, parent=None, done_ms: int = DONE_MS, cancelled_ms: int = CANCELLED_MS, failed_ms: int = FAILED_MS):
        super().__init__(parent, radius=12.0, solid=True)
        self.setObjectName("DownloadToast")
        self._expiry = {
            DownloadState.DONE: done_ms,
            DownloadState.CANCELLED: cancelled_ms,
            DownloadState.FAILED: failed_ms,
        }
        self._rows: list[DownloadRow] = []
        self.more = QLabel()
        self.more.setObjectName("DownloadMore")
        self.more.setFixedHeight(MORE_HEIGHT)
        self.more.hide()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(14, 10, 8, 10)
        self._layout.setSpacing(ROW_SPACING)
        self._layout.addWidget(self.more)
        self.hide()

    @property
    def rows(self) -> list[DownloadRow]:
        return list(self._rows)

    @property
    def visible_rows(self) -> list[DownloadRow]:
        return self._rows[:MAX_ROWS]

    def add_item(self, item: DownloadItem) -> None:
        row = DownloadRow(item, self._expiry, self)
        row.dismissed.connect(self._remove)
        item.changed.connect(row.refresh)
        self._rows.append(row)
        self._layout.insertWidget(len(self._rows) - 1, row)
        self._sync()
        self.changed.emit()

    def _remove(self, row: DownloadRow) -> None:
        if row not in self._rows:
            return
        self._rows.remove(row)
        self._layout.removeWidget(row)
        row.hide()
        row.deleteLater()
        self._sync()
        self.changed.emit()

    def _sync(self) -> None:
        for index, row in enumerate(self._rows):
            row.setVisible(index < MAX_ROWS)
        hidden = len(self._rows) - MAX_ROWS
        self.more.setVisible(hidden > 0)
        if hidden > 0:
            self.more.setText(tr("download.more", count=hidden))
        self.setVisible(bool(self._rows))

    def fit_to(self, available: int) -> None:
        width = max(MIN_WIDTH, min(MAX_WIDTH, available))
        margins = self._layout.contentsMargins()
        shown = len(self.visible_rows)
        height = shown * ROW_HEIGHT + max(0, shown - 1) * ROW_SPACING
        if self.more.isVisibleTo(self):
            height += ROW_SPACING + MORE_HEIGHT
        self.setFixedWidth(width)
        self.setFixedHeight(height + margins.top() + margins.bottom() + self._pad * 2 + self._shadow_dy)
