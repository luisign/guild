from __future__ import annotations
from PySide6.QtCore import QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget
from shiboken6 import isValid
from guild.i18n import tr
from guild.ui import icons, theme

DEFAULT_WIDTH = 480
MIN_WIDTH = 280
HANDLE_WIDTH = 10
HEADER_HEIGHT = 34
GRIP_LENGTH = 36
GRIP_THICKNESS = 4
_INTERNAL_SCHEMES = {"devtools", "about", "data", "blob", "qrc"}

class DevToolsPage(QWebEnginePage):
    link_requested = Signal(QUrl)

    def __init__(self, profile, parent=None):
        super().__init__(profile, parent)
        self.newWindowRequested.connect(self._on_new_window)

    def acceptNavigationRequest(self, url: QUrl, nav_type, is_main_frame: bool) -> bool:
        if not is_main_frame or url.scheme() in _INTERNAL_SCHEMES:
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)
        if nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            self.link_requested.emit(url)
        return False

    def _on_new_window(self, request) -> None:
        self.link_requested.emit(request.requestedUrl())

class DevToolsHandle(QWidget):
    dragged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DevToolsHandle")
        self.setFixedWidth(HANDLE_WIDTH)
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self.setToolTip(tr("devtools.resize"))
        self.setAccessibleName(tr("devtools.resize"))
        self._origin: tuple[float, int] | None = None
        self._hover = False
        theme.notifier.changed.connect(self.update)

    @property
    def dragging(self) -> bool:
        return self._origin is not None

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._origin = (event.globalPosition().x(), self.parentWidget().width())
        self.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._origin is None:
            super().mouseMoveEvent(event)
            return
        start_x, start_width = self._origin
        self.dragged.emit(round(start_width + start_x - event.globalPosition().x()))
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._origin is None:
            super().mouseReleaseEvent(event)
            return
        self._origin = None
        self.update()
        event.accept()

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self._hover = False
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        palette = theme.PALETTE
        painter.fillRect(self.rect(), QColor(palette["background"]))
        painter.setPen(QColor(palette["border"]))
        painter.drawLine(0, 0, 0, self.height())
        painter.drawLine(self.width() - 1, 0, self.width() - 1, self.height())
        active = self._hover or self._origin is not None
        grip = QRectF(
            (self.width() - GRIP_THICKNESS) / 2,
            (self.height() - GRIP_LENGTH) / 2,
            GRIP_THICKNESS,
            GRIP_LENGTH,
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette["accent" if active else "border_strong"]))
        painter.drawRoundedRect(grip, GRIP_THICKNESS / 2, GRIP_THICKNESS / 2)
        painter.end()

class DevToolsPanel(QFrame):
    close_requested = Signal()
    width_requested = Signal(int)
    link_requested = Signal(QUrl)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DevToolsPanel")
        self._inspected: QWebEnginePage | None = None
        self._page: DevToolsPage | None = None
        self._view: QWebEngineView | None = None
        self._loaded = False
        self._inspect_pending = False

        self.handle = DevToolsHandle(self)
        self.handle.dragged.connect(self.width_requested)

        self.title_label = QLabel(tr("devtools.title"))
        self.title_label.setObjectName("DevToolsTitle")
        self.close_button = QToolButton()
        icons.bind(self.close_button, "close", 16)
        self.close_button.setIconSize(QSize(16, 16))
        self.close_button.setToolTip(tr("devtools.close"))
        self.close_button.setAccessibleName(tr("devtools.close"))
        self.close_button.clicked.connect(self.close_requested)

        self.header = QFrame()
        self.header.setObjectName("DevToolsHeader")
        self.header.setFixedHeight(HEADER_HEIGHT)
        header_row = QHBoxLayout(self.header)
        header_row.setContentsMargins(12, 0, 6, 0)
        header_row.setSpacing(6)
        header_row.addWidget(self.title_label, 1)
        header_row.addWidget(self.close_button)

        self._column = QVBoxLayout()
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(0)
        self._column.addWidget(self.header)

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.handle)
        row.addLayout(self._column, 1)
        self.hide()

    @property
    def inspected(self) -> QWebEnginePage | None:
        return self._inspected

    @property
    def view(self) -> QWebEngineView | None:
        return self._view

    @property
    def attached(self) -> bool:
        return self._inspected is not None

    def attach(self, inspected: QWebEnginePage) -> None:
        self.detach()
        view = QWebEngineView(self)
        view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        page = DevToolsPage(inspected.profile(), view)
        page.setBackgroundColor(QColor(theme.PALETTE["surface"]))
        view.setPage(page)
        page.link_requested.connect(self.link_requested)
        page.loadFinished.connect(self._on_loaded)
        self._column.addWidget(view, 1)
        self._inspected, self._page, self._view = inspected, page, view
        inspected.setDevToolsPage(page)

    def detach(self) -> None:
        inspected, view = self._inspected, self._view
        self._inspected = self._page = self._view = None
        self._loaded = False
        self._inspect_pending = False
        if inspected is not None and isValid(inspected):
            inspected.setDevToolsPage(None)
        if view is not None:
            self._column.removeWidget(view)
            view.hide()
            view.deleteLater()

    def focus_view(self) -> None:
        if self._view is not None:
            self._view.setFocus()

    def inspect_element(self) -> None:
        if self._inspected is None:
            return
        if self._loaded:
            self._run_inspect()
        else:
            self._inspect_pending = True

    def _on_loaded(self, _ok: bool) -> None:
        self._loaded = True
        if self._inspect_pending:
            self._run_inspect()

    def _run_inspect(self) -> None:
        self._inspect_pending = False
        if self._inspected is not None and isValid(self._inspected):
            self._inspected.triggerAction(QWebEnginePage.WebAction.InspectElement)
