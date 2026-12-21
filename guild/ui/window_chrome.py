from __future__ import annotations
from PySide6.QtCore import QObject, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QHBoxLayout, QMainWindow, QToolButton, QWidget
from guild.i18n import tr
from guild.ui import icons
from guild.ui.glass import GlassFrame
from guild.ui.theme import PALETTE, effects_enabled, notifier

RESIZE_MARGIN = 8
RESIZE_CORNER = 16
WINDOW_MARGIN = 10
WINDOW_RADIUS = 16
GRIP_INNER = 2
SHADOW_ALPHA = 46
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

def grip_metrics(window_margin: int) -> tuple[int, int]:
    if window_margin <= 0:
        return RESIZE_MARGIN, RESIZE_CORNER
    return window_margin + GRIP_INNER, window_margin + RESIZE_CORNER

def top_rounded_path(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    radius = max(0.0, min(radius, rect.width() / 2, rect.height()))
    diameter = 2 * radius
    path.moveTo(rect.left(), rect.bottom())
    path.lineTo(rect.left(), rect.top() + radius)
    path.arcTo(QRectF(rect.left(), rect.top(), diameter, diameter), 180, -90)
    path.lineTo(rect.right() - radius, rect.top())
    path.arcTo(QRectF(rect.right() - diameter, rect.top(), diameter, diameter), 90, -90)
    path.lineTo(rect.right(), rect.bottom())
    path.closeSubpath()
    return path

def rounded_region(size: QSize, radius: int) -> QRegion:
    path = top_rounded_path(QRectF(0, 0, size.width(), size.height()), radius)
    return QRegion(path.toFillPolygon().toPolygon())

class RoundedBody(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("WindowBody")
        self._radius = 0
        notifier.changed.connect(self.update)

    @property
    def radius(self) -> int:
        return self._radius

    def set_radius(self, radius: int) -> None:
        if radius == self._radius:
            return
        self._radius = radius
        self._apply_mask()
        self.update()

    def _brush(self):
        if not effects_enabled():
            return QColor(PALETTE["background"])
        fill = QLinearGradient(0, 0, 0, self.height())
        fill.setColorAt(0.0, QColor(PALETTE["gradient_top"]))
        fill.setColorAt(1.0, QColor(PALETTE["gradient_bottom"]))
        return fill

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._radius <= 0:
            painter.fillRect(self.rect(), self._brush())
        else:
            painter.setBrush(self._brush())
            painter.setPen(QPen(QColor(PALETTE["border"]), 1))
            ring = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            painter.drawPath(top_rounded_path(ring, self._radius - 0.5))
        painter.end()

    def _apply_mask(self) -> None:
        if self._radius <= 0:
            self.clearMask()
        else:
            self.setMask(rounded_region(self.size(), self._radius))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._radius > 0:
            self._apply_mask()

class WindowFrame(QWidget):
    def __init__(self, body: QWidget, margin: int, parent=None):
        super().__init__(parent)
        self.setObjectName("WindowFrame")
        self._margin = margin
        self._radius = 0
        self._shadow = False
        notifier.changed.connect(self.update)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(margin, margin, margin, margin)
        layout.setSpacing(0)
        layout.addWidget(body)
        self._layout = layout

    @property
    def margin(self) -> int:
        return self._margin

    def set_margin(self, margin: int) -> None:
        if margin == self._margin:
            return
        self._margin = margin
        self._layout.setContentsMargins(margin, margin, margin, margin)
        self.update()

    @property
    def radius(self) -> int:
        return self._radius

    def set_radius(self, radius: int) -> None:
        self._radius = radius
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        edge = self._margin
        body = QRectF(edge, edge, self.width() - 2 * edge, self.height() - 2 * edge)
        if effects_enabled():
            for distance in range(1, self._margin + 1):
                fade = 1.0 - distance / (self._margin + 1)
                painter.setPen(QPen(QColor(0, 0, 0, int(SHADOW_ALPHA * fade * fade))))
                reach = distance - 0.5
                painter.drawPath(top_rounded_path(body.adjusted(-reach, -reach, reach, reach), self._radius + reach))
        painter.end()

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
        icons.bind(self, "close", BUTTON_ICON_SIZE)

    def enterEvent(self, event):
        icons.bind(self, "close", BUTTON_ICON_SIZE, HOVER_ICON_COLOR)
        super().enterEvent(event)

    def leaveEvent(self, event):
        icons.bind(self, "close", BUTTON_ICON_SIZE)
        super().leaveEvent(event)

class WindowControls(QWidget):
    def __init__(self, window: QMainWindow, parent=None):
        super().__init__(parent)
        self._window = window
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.minimize_button = self._make_button(QToolButton(), "minimize", "WindowButton", tr("window.minimize"))
        self.maximize_button = self._make_button(QToolButton(), "maximize", "WindowButton", tr("window.maximize"))
        self.close_button = self._make_button(CloseButton(), None, "CloseButton", tr("window.close"))
        for button in (self.minimize_button, self.maximize_button, self.close_button):
            layout.addWidget(button)
        self.minimize_button.clicked.connect(window.showMinimized)
        self.maximize_button.clicked.connect(self.toggle_maximize)
        self.close_button.clicked.connect(window.close)

    @staticmethod
    def _make_button(button: QToolButton, icon_name: str | None, object_name: str, tooltip: str) -> QToolButton:
        button.setObjectName(object_name)
        if icon_name is not None:
            icons.bind(button, icon_name, BUTTON_ICON_SIZE)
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
        icons.bind(self.maximize_button, "restore" if maximized else "maximize", BUTTON_ICON_SIZE)
        tooltip = tr("window.restore") if maximized else tr("window.maximize")
        self.maximize_button.setToolTip(tooltip)
        self.maximize_button.setAccessibleName(tooltip)
        self.setVisible(not self._window.isFullScreen())

class WindowChrome(QObject):
    def __init__(self, window: QMainWindow, top_bar: TopBar, margin: int = WINDOW_MARGIN):
        super().__init__(window)
        self._window = window
        self._margin = max(0, margin)
        self.frame: WindowFrame | None = None
        self.body: RoundedBody | None = None
        self.controls = WindowControls(window)
        self.grips = [EdgeGrip(edges, window) for edges in GRIP_EDGES]
        top_bar.move_requested.connect(self.start_move)
        top_bar.maximize_requested.connect(self._toggle_maximize_from_bar)

    def wrap(self, body: QWidget) -> QWidget:
        if self._margin <= 0:
            return body
        self._window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._window.setProperty("translucent", True)
        self.frame = WindowFrame(body, self._margin)
        if isinstance(body, RoundedBody):
            self.body = body
        self._apply_radius()
        return self.frame

    def current_radius(self) -> int:
        if self._window.isMaximized() or self._window.isFullScreen():
            return 0
        return WINDOW_RADIUS

    def _apply_radius(self) -> None:
        radius = self.current_radius()
        if self.frame is not None:
            self.frame.set_radius(radius)
        if self.body is not None:
            self.body.set_radius(radius)

    @property
    def margin(self) -> int:
        return self._margin

    def current_margin(self) -> int:
        if self._window.isMaximized() or self._window.isFullScreen():
            return 0
        return self._margin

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
        if self.frame is not None:
            self.frame.set_margin(self.current_margin())
            self._apply_radius()
        self.layout_grips()

    def layout_grips(self) -> None:
        resizable = not (self._window.isMaximized() or self._window.isFullScreen())
        margin, corner = grip_metrics(self._margin)
        for grip in self.grips:
            grip.setGeometry(grip_rect(grip.edges, self._window.size(), margin, corner))
            grip.setVisible(resizable)
            if resizable:
                grip.raise_()
