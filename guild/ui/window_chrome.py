from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QMainWindow, QToolButton, QWidget

from guild.ui import icons
from guild.ui.glass import GlassFrame

RESIZE_MARGIN = 4
RESIZE_CORNER = 10
DRAG_AREA_WIDTH = 18
BUTTON_ICON_SIZE = 18
HOVER_ICON_COLOR = "#FFFFFF"

Edge = Qt.Edge

_CURSORS = {
    Edge.LeftEdge: Qt.CursorShape.SizeHorCursor,
    Edge.RightEdge: Qt.CursorShape.SizeHorCursor,
    Edge.TopEdge: Qt.CursorShape.SizeVerCursor,
    Edge.BottomEdge: Qt.CursorShape.SizeVerCursor,
    Edge.LeftEdge | Edge.TopEdge: Qt.CursorShape.SizeFDiagCursor,
    Edge.RightEdge | Edge.BottomEdge: Qt.CursorShape.SizeFDiagCursor,
    Edge.RightEdge | Edge.TopEdge: Qt.CursorShape.SizeBDiagCursor,
    Edge.LeftEdge | Edge.BottomEdge: Qt.CursorShape.SizeBDiagCursor,
}

GRIP_EDGES = tuple(_CURSORS)

def cursor_for(edges: Qt.Edge) -> Qt.CursorShape:
    return _CURSORS[edges]

def grip_rect(edges: Qt.Edge, size: QSize, margin: int = RESIZE_MARGIN, corner: int = RESIZE_CORNER) -> QRect:
    width, height = size.width(), size.height()
    right = bool(edges & Edge.RightEdge)
    bottom = bool(edges & Edge.BottomEdge)
    horizontal = right or bool(edges & Edge.LeftEdge)
    vertical = bottom or bool(edges & Edge.TopEdge)
    if horizontal and vertical:
        return QRect(width - corner if right else 0, height - corner if bottom else 0, corner, corner)
    if horizontal:
        return QRect(width - margin if right else 0, corner, margin, max(0, height - 2 * corner))
    return QRect(corner, height - margin if bottom else 0, max(0, width - 2 * corner), margin)

class EdgeGrip(QWidget):
    def __init__(self, edges: Qt.Edge, window: QMainWindow):
        super().__init__(window)
        self.edges = edges
        self.setCursor(cursor_for(edges))

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        handle = self.window().windowHandle()
        if handle is not None:
            handle.startSystemResize(self.edges)
        event.accept()

class DragArea(QWidget):
    def __init__(self, width: int = DRAG_AREA_WIDTH, parent=None):
        super().__init__(parent)
        self.setObjectName("DragArea")
        self.setFixedWidth(width)

class TopBar(GlassFrame):
    move_requested = Signal()
    maximize_requested = Signal()

    def _is_drag_point(self, point: QPoint) -> bool:
        child = self.childAt(point)
        return child is None or isinstance(child, DragArea)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._is_drag_point(event.position().toPoint()):
            self.move_requested.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._is_drag_point(event.position().toPoint()):
            self.maximize_requested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

class CloseButton(QToolButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._normal = icons.icon("close", BUTTON_ICON_SIZE)
        self._hover = QIcon(icons.pixmap("close", HOVER_ICON_COLOR, BUTTON_ICON_SIZE))
        self.setIcon(self._normal)

    def enterEvent(self, event):
        self.setIcon(self._hover)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.setIcon(self._normal)
        super().leaveEvent(event)

class WindowControls(QWidget):
    def __init__(self, window: QMainWindow, parent=None):
        super().__init__(parent)
        self._window = window
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.minimize_button = self._make_button(QToolButton(), "minimize", "WindowButton", "Minimizar")
        self.maximize_button = self._make_button(QToolButton(), "maximize", "WindowButton", "Maximizar")
        self.close_button = self._make_button(CloseButton(), None, "CloseButton", "Fechar")
        for button in (self.minimize_button, self.maximize_button, self.close_button):
            layout.addWidget(button)
        self.minimize_button.clicked.connect(window.showMinimized)
        self.maximize_button.clicked.connect(self.toggle_maximize)
        self.close_button.clicked.connect(window.close)

    @staticmethod
    def _make_button(button: QToolButton, icon_name: str | None, object_name: str, tooltip: str) -> QToolButton:
        button.setObjectName(object_name)
        if icon_name is not None:
            button.setIcon(icons.icon(icon_name, BUTTON_ICON_SIZE))
        button.setIconSize(QSize(BUTTON_ICON_SIZE, BUTTON_ICON_SIZE))
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button

    def toggle_maximize(self) -> None:
        if self._window.isMaximized() or self._window.isFullScreen():
            self._window.showNormal()
        else:
            self._window.showMaximized()

    def sync(self) -> None:
        maximized = self._window.isMaximized()
        self.maximize_button.setIcon(icons.icon("restore" if maximized else "maximize", BUTTON_ICON_SIZE))
        tooltip = "Restaurar" if maximized else "Maximizar"
        self.maximize_button.setToolTip(tooltip)
        self.maximize_button.setAccessibleName(tooltip)
        self.setVisible(not self._window.isFullScreen())

class WindowChrome(QObject):
    def __init__(self, window: QMainWindow, top_bar: TopBar):
        super().__init__(window)
        self._window = window
        self.controls = WindowControls(window)
        self.grips = [EdgeGrip(edges, window) for edges in GRIP_EDGES]
        top_bar.move_requested.connect(self.start_move)
        top_bar.maximize_requested.connect(self._toggle_maximize_from_bar)

    def _toggle_maximize_from_bar(self) -> None:
        if not self._window.isFullScreen():
            self.controls.toggle_maximize()

    def start_move(self) -> None:
        if self._window.isFullScreen():
            return
        handle = self._window.windowHandle()
        if handle is not None:
            handle.startSystemMove()

    def sync(self) -> None:
        self.controls.sync()
        self.layout_grips()

    def layout_grips(self) -> None:
        resizable = not (self._window.isMaximized() or self._window.isFullScreen())
        for grip in self.grips:
            grip.setGeometry(grip_rect(grip.edges, self._window.size()))
            grip.setVisible(resizable)
            if resizable:
                grip.raise_()
