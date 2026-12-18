from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QGraphicsItem, QGraphicsObject, QGraphicsScene, QGraphicsView

from guild.core import map_layout
from guild.core.navigation_graph import PageNode
from guild.ui import theme

CARD_W = map_layout.CARD_W
CARD_H = map_layout.CARD_H
RADIUS = 12.0
SHADOW_PAD = 10.0
CLICK_THRESHOLD = 5.0
ICON_SIZE = 28.0
PADDING = 14.0
SCENE_EXTENT = 50000.0
ARROW_LENGTH = 9.0
ARROW_HALF_WIDTH = 4.5

class NodeItem(QGraphicsObject):
    clicked = Signal(int)

    def __init__(self, node_id: int):
        super().__init__()
        self.node_id = node_id
        self.title = ""
        self.domain = ""
        self.active = False
        self.hovered = False
        self._press_pos: QPointF | None = None
        self._effects = theme.effects_enabled()
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setZValue(1)
        if self._effects:
            self.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)

    def apply(self, node: PageNode, active: bool) -> None:
        title = node.display_title
        domain = node.domain
        tooltip = title if not node.url or node.url == "about:blank" else f"{title}\n{node.url}"
        changed = (title, domain, active) != (self.title, self.domain, self.active)
        self.title, self.domain, self.active = title, domain, active
        self.setToolTip(tooltip)
        if (node.x, node.y) != (self.x(), self.y()):
            self.setPos(node.x, node.y)
        if changed:
            self.update()

    def card_rect(self) -> QRectF:
        return QRectF(-CARD_W / 2, -CARD_H / 2, CARD_W, CARD_H)

    def boundingRect(self) -> QRectF:
        return self.card_rect().adjusted(-SHADOW_PAD, -SHADOW_PAD, SHADOW_PAD, SHADOW_PAD + 3)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(self.card_rect(), RADIUS, RADIUS)
        return path

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        palette = theme.PALETTE
        rect = self.card_rect()
        if self._effects:
            self._paint_shadow(painter, rect)

        if self.active:
            pen = QPen(QColor(palette["accent"]), 2.0)
        elif self.hovered:
            pen = QPen(QColor(palette["text_secondary"]), 1.0)
        else:
            pen = QPen(QColor(palette["border"]), 1.0)
        fill = QColor(255, 255, 255, 245) if self._effects else QColor(palette["surface"])
        painter.setPen(pen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), RADIUS, RADIUS)

        self._paint_icon(painter, rect)
        self._paint_text(painter, rect)

    def _paint_shadow(self, painter: QPainter, rect: QRectF) -> None:
        red, green, blue = theme.SHADOW_RGB
        painter.setPen(Qt.PenStyle.NoPen)
        layers = 5
        for i in range(layers, 0, -1):
            alpha = int(theme.SHADOW_ALPHA * (layers - i + 1) / layers / 2.0)
            painter.setBrush(QColor(red, green, blue, alpha))
            painter.drawRoundedRect(rect.adjusted(-i, -i, i, i).translated(0, 2), RADIUS + i, RADIUS + i)

    def _paint_icon(self, painter: QPainter, rect: QRectF) -> None:
        palette = theme.PALETTE
        icon_rect = QRectF(rect.left() + PADDING, rect.center().y() - ICON_SIZE / 2, ICON_SIZE, ICON_SIZE)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette["background"]) if self._effects else QColor(palette["border"]))
        painter.drawEllipse(icon_rect)
        if self.domain:
            font = QFont(painter.font())
            font.setPixelSize(13)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor(palette["text_secondary"]))
            painter.drawText(icon_rect, Qt.AlignmentFlag.AlignCenter, self.domain[0].upper())

    def _paint_text(self, painter: QPainter, rect: QRectF) -> None:
        palette = theme.PALETTE
        left = rect.left() + PADDING + ICON_SIZE + 10
        width = rect.right() - PADDING - left
        title_font = QFont(painter.font())
        title_font.setPixelSize(13)
        title_font.setWeight(QFont.Weight.DemiBold)
        domain_font = QFont(painter.font())
        domain_font.setPixelSize(11)
        domain_font.setWeight(QFont.Weight.Normal)

        centre = rect.center().y()
        title_top = centre - 10 if not self.domain else centre - 19
        painter.setFont(title_font)
        painter.setPen(QColor(palette["text"]))
        title = painter.fontMetrics().elidedText(self.title, Qt.TextElideMode.ElideRight, int(width))
        painter.drawText(
            QRectF(left, title_top, width, 20),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title,
        )
        if self.domain:
            painter.setFont(domain_font)
            painter.setPen(QColor(palette["text_secondary"]))
            domain = painter.fontMetrics().elidedText(self.domain, Qt.TextElideMode.ElideRight, int(width))
            painter.drawText(
                QRectF(left, centre + 1, width, 18),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                domain,
            )

    def hoverEnterEvent(self, event) -> None:
        self.hovered = True
        self.update()

    def hoverLeaveEvent(self, event) -> None:
        self.hovered = False
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.scenePos()
            event.accept()
        else:
            event.ignore()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._press_pos is None:
            return
        moved = (event.scenePos() - self._press_pos).manhattanLength()
        self._press_pos = None
        if moved <= CLICK_THRESHOLD:
            self.clicked.emit(self.node_id)

class EdgeItem(QGraphicsItem):
    def __init__(self, start: QPointF, end: QPointF):
        super().__init__()
        self.setZValue(0)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self._curve = QPainterPath()
        self._arrow = QPolygonF()
        self._build(start, end)

    def _build(self, start: QPointF, end: QPointF) -> None:
        reach = max(abs(end.x() - start.x()) * 0.5, 40.0)
        first = QPointF(start.x() + reach, start.y())
        second = QPointF(end.x() - reach, end.y())
        self._curve = QPainterPath(start)
        self._curve.cubicTo(first, second, end)

        dx, dy = end.x() - second.x(), end.y() - second.y()
        length = math.hypot(dx, dy) or 1.0
        ux, uy = dx / length, dy / length
        back = QPointF(end.x() - ux * ARROW_LENGTH, end.y() - uy * ARROW_LENGTH)
        side = QPointF(-uy * ARROW_HALF_WIDTH, ux * ARROW_HALF_WIDTH)
        self._arrow = QPolygonF([end, back + side, back - side])

    def boundingRect(self) -> QRectF:
        return self._curve.boundingRect().united(self._arrow.boundingRect()).adjusted(-4, -4, 4, 4)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(theme.PALETTE["map_line"])
        pen = QPen(color, 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self._curve)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(self._arrow)

class MapView(QGraphicsView):
    node_activated = Signal(int)
    back_requested = Signal()

    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.setObjectName("MapView")
        self._manager = manager
        self._nodes: dict[int, NodeItem] = {}
        self._edges: list[EdgeItem] = []

        scene = QGraphicsScene(self)
        scene.setSceneRect(-SCENE_EXTENT, -SCENE_EXTENT, 2 * SCENE_EXTENT, 2 * SCENE_EXTENT)
        self.setScene(scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        manager.page_opened.connect(self._on_graph_changed)
        manager.page_closed.connect(self._on_graph_changed)
        manager.node_changed.connect(self._on_graph_changed)
        manager.active_changed.connect(self._on_graph_changed)

    def node_items(self) -> dict[int, NodeItem]:
        return dict(self._nodes)

    def edge_count(self) -> int:
        return len(self._edges)

    def item_for(self, node_id: int) -> NodeItem | None:
        return self._nodes.get(node_id)

    def open(self) -> None:
        self.resetTransform()
        self.refresh()
        active = self._nodes.get(self._manager.graph.active_id)
        if active is not None:
            self.centerOn(active)
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def refresh(self) -> None:
        graph = self._manager.graph
        nodes = {node.id: node for node in graph.nodes()}
        scene = self.scene()

        for node_id in [i for i in self._nodes if i not in nodes]:
            scene.removeItem(self._nodes.pop(node_id))
        for node in nodes.values():
            item = self._nodes.get(node.id)
            if item is None:
                item = NodeItem(node.id)
                item.clicked.connect(self.node_activated)
                scene.addItem(item)
                self._nodes[node.id] = item
            item.apply(node, node.id == graph.active_id)

        for edge in self._edges:
            scene.removeItem(edge)
        self._edges = []
        for node in nodes.values():
            if node.parent_id is None:
                continue
            parent_item, child_item = self._nodes[node.parent_id], self._nodes[node.id]
            start = QPointF(parent_item.x() + CARD_W / 2, parent_item.y())
            end = QPointF(child_item.x() - CARD_W / 2, child_item.y())
            edge = EdgeItem(start, end)
            scene.addItem(edge)
            self._edges.append(edge)

    def _on_graph_changed(self, *_args) -> None:
        if self.isVisible():
            self.refresh()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.back_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)
