from __future__ import annotations
import math
from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPixmap,
    QPolygonF,
    QTransform,
)
from PySide6.QtWidgets import QGraphicsItem, QGraphicsObject, QGraphicsScene, QGraphicsView, QMenu
from guild.core import map_layout
from guild.core.navigation_graph import PageNode
from guild.i18n import tr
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
CLOSE_SIZE = 18.0
CLOSE_MARGIN = 8.0
ADD_SIZE = 22.0
ADD_GAP = 8.0
TEXT_RIGHT_RESERVE = 30.0
ZOOM_STEP = 1.15
MIN_ZOOM = 0.25
MAX_ZOOM = 2.5
EDGE_HIT_WIDTH = 8.0
PAN_KEEP_VISIBLE = 80.0
FAVICON_SIZE = 16.0
FAVICON_PIXELS = 32
BADGE_SIZE = 9.0
SPINNER_GAP = 3.0
SPINNER_STEP = 30
SPINNER_ARC = 100
SPIN_INTERVAL_MS = 60
GRID_STEP = 24.0
GRID_FULL = 20.0
GRID_HIDE = 10.0
GRID_DOT_RADIUS = 1.0
GRID_DOT_MIN = 0.8
GRID_DOT_MAX = 1.4
GRID_MAX_DOTS = 40000

def grid_plan(zoom: float) -> tuple[float, float]:
    level = 0
    while GRID_STEP * zoom * 2**level < GRID_FULL and level < 40:
        level += 1
    step = GRID_STEP * 2**level
    if level == 0:
        return step, 0.0
    fine = step * zoom / 2
    fade = (fine - GRID_HIDE) / (GRID_FULL - GRID_HIDE)
    return step, fade

def grid_dot_radius(zoom: float) -> float:
    return GRID_DOT_RADIUS * min(GRID_DOT_MAX, max(GRID_DOT_MIN, math.sqrt(zoom)))

def grid_points(area: QRectF, step: float, transform: QTransform, skip_coarse: bool = False) -> QPolygonF:
    first_x, last_x = math.floor(area.left() / step), math.ceil(area.right() / step)
    first_y, last_y = math.floor(area.top() / step), math.ceil(area.bottom() / step)
    points = QPolygonF()
    if (last_x - first_x + 1) * (last_y - first_y + 1) > GRID_MAX_DOTS:
        return points
    scale_x, scale_y = transform.m11(), transform.m22()
    shift_x, shift_y = transform.dx(), transform.dy()
    columns = [(ix, math.floor(ix * step * scale_x + shift_x) + 0.5) for ix in range(first_x, last_x + 1)]
    for iy in range(first_y, last_y + 1):
        y = math.floor(iy * step * scale_y + shift_y) + 0.5
        for ix, x in columns:
            if skip_coarse and ix % 2 == 0 and iy % 2 == 0:
                continue
            points.append(QPointF(x, y))
    return points

class SpinnerItem(QGraphicsItem):
    def __init__(self, parent: QGraphicsItem):
        super().__init__(parent)
        self.angle = 0
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setZValue(2)

    @staticmethod
    def radius() -> float:
        return ICON_SIZE / 2 + SPINNER_GAP

    def boundingRect(self) -> QRectF:
        reach = self.radius() + 2
        return QRectF(-reach, -reach, 2 * reach, 2 * reach)

    def advance_angle(self) -> None:
        self.angle = (self.angle + SPINNER_STEP) % 360
        self.update()

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(theme.PALETTE["accent"]), 2.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        reach = self.radius()
        painter.drawArc(QRectF(-reach, -reach, 2 * reach, 2 * reach), -self.angle * 16, SPINNER_ARC * 16)

class NodeItem(QGraphicsObject):
    clicked = Signal(int)
    moved = Signal(int, float, float)
    close_requested = Signal(int)
    add_requested = Signal(int)

    def __init__(self, node_id: int):
        super().__init__()
        self.node_id = node_id
        self.title = ""
        self.domain = ""
        self.active = False
        self.fresh = False
        self.loading = False
        self.icon_pixmap: QPixmap | None = None
        self._icon_key = 0
        self.hovered = False
        self.close_hovered = False
        self.add_hovered = False
        self.has_children = False
        self.page_tip = ""
        self.dragging = False
        self._press_screen: QPoint | None = None
        self._press_offset = QPointF()
        self._press_on_close = False
        self._press_on_add = False
        self._effects = theme.effects_enabled()
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setZValue(1)
        if self._effects:
            self.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)
        self.spinner = SpinnerItem(self)
        self.spinner.setPos(self.icon_rect().center())
        self.spinner.setVisible(False)

    def apply(
        self,
        node: PageNode,
        active: bool,
        icon: QIcon | None = None,
        loading: bool = False,
        fresh: bool = False,
        has_children: bool = False,
    ) -> None:
        title = node.display_title
        domain = node.domain
        tooltip = title if not node.url or node.url == "about:blank" else f"{title}\n{node.url}"
        key = 0 if icon is None or icon.isNull() else icon.cacheKey()
        changed = (title, domain, active, key, fresh, has_children) != (
            self.title,
            self.domain,
            self.active,
            self._icon_key,
            self.fresh,
            self.has_children,
        )
        self.title, self.domain, self.active, self.fresh = title, domain, active, fresh
        self.has_children = has_children
        if has_children:
            self.add_hovered = False
        if key != self._icon_key:
            self._icon_key = key
            self.icon_pixmap = None if key == 0 else icon.pixmap(QSize(FAVICON_PIXELS, FAVICON_PIXELS))
        self.page_tip = tooltip
        self.setToolTip(tr("map.add_tip") if self.add_hovered else tooltip)
        if (node.x, node.y) != (self.x(), self.y()):
            self.setPos(node.x, node.y)
        self.loading = loading
        self.spinner.setVisible(loading)
        if changed:
            self.update()

    def card_rect(self) -> QRectF:
        return QRectF(-CARD_W / 2, -CARD_H / 2, CARD_W, CARD_H)

    def icon_rect(self) -> QRectF:
        rect = self.card_rect()
        return QRectF(rect.left() + PADDING, rect.center().y() - ICON_SIZE / 2, ICON_SIZE, ICON_SIZE)

    def add_rect(self) -> QRectF:
        rect = self.card_rect()
        return QRectF(rect.right() + ADD_GAP, rect.center().y() - ADD_SIZE / 2, ADD_SIZE, ADD_SIZE)

    def add_visible(self) -> bool:
        return not self.has_children

    def boundingRect(self) -> QRectF:
        return self.card_rect().adjusted(-SHADOW_PAD, -SHADOW_PAD, ADD_GAP + ADD_SIZE + 2, SHADOW_PAD + 3)

    def close_rect(self) -> QRectF:
        rect = self.card_rect()
        return QRectF(rect.right() - CLOSE_MARGIN - CLOSE_SIZE, rect.top() + CLOSE_MARGIN, CLOSE_SIZE, CLOSE_SIZE)

    def close_visible(self) -> bool:
        return self.hovered and not self.dragging

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(self.card_rect(), RADIUS, RADIUS)
        if self.add_visible():
            path.addEllipse(self.add_rect())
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
            pen = QPen(QColor(palette["border"] if self._effects else palette["border_strong"]), 1.0)
        inset = pen.widthF() / 2.0
        body = rect.adjusted(inset, inset, -inset, -inset)
        painter.setPen(pen)
        painter.setBrush(self._fill(body))
        painter.drawRoundedRect(body, RADIUS, RADIUS)
        if self._effects:
            self._paint_highlight(painter, body)

        self._paint_icon(painter, rect)
        self._paint_text(painter, rect)
        if self.close_visible():
            self._paint_close(painter)
        if self.add_visible():
            self._paint_add(painter)

    def _fill(self, body: QRectF):
        if not self._effects:
            return QColor(theme.PALETTE["surface"])
        gradient = QLinearGradient(body.topLeft(), body.bottomLeft())
        gradient.setColorAt(0.0, QColor(*theme.NODE_FILL_TOP))
        gradient.setColorAt(1.0, QColor(*theme.NODE_FILL_BOTTOM))
        return gradient

    def _paint_highlight(self, painter: QPainter, body: QRectF) -> None:
        inner = body.adjusted(1.5, 1.5, -1.5, -1.5)
        path = QPainterPath()
        path.moveTo(inner.left() + RADIUS, inner.top())
        path.lineTo(inner.right() - RADIUS, inner.top())
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(*theme.NODE_HIGHLIGHT), 1.0))
        painter.drawPath(path)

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
        icon_rect = self.icon_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.blend(palette["border"], 0.6, palette["surface"])))
        painter.drawEllipse(icon_rect)
        if self.icon_pixmap is not None:
            side = FAVICON_SIZE
            target = QRectF(0, 0, side, side)
            target.moveCenter(icon_rect.center())
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(target, self.icon_pixmap, QRectF(self.icon_pixmap.rect()))
        elif self.domain:
            font = QFont(painter.font())
            font.setPixelSize(13)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor(palette["text_secondary"]))
            painter.drawText(icon_rect, Qt.AlignmentFlag.AlignCenter, self.domain[0].upper())
        if self.fresh:
            self._paint_badge(painter, icon_rect)

    def _paint_badge(self, painter: QPainter, icon_rect: QRectF) -> None:
        palette = theme.PALETTE
        badge = QRectF(0, 0, BADGE_SIZE, BADGE_SIZE)
        badge.moveCenter(QPointF(icon_rect.right() - 1.0, icon_rect.top() + 1.0))
        painter.setPen(QPen(QColor(palette["surface"]), 1.5))
        painter.setBrush(QColor(palette["accent"]))
        painter.drawEllipse(badge)

    def _paint_text(self, painter: QPainter, rect: QRectF) -> None:
        palette = theme.PALETTE
        left = rect.left() + PADDING + ICON_SIZE + 10
        width = rect.right() - TEXT_RIGHT_RESERVE - left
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

    def _paint_close(self, painter: QPainter) -> None:
        palette = theme.PALETTE
        box = self.close_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette["border"]) if self.close_hovered else QColor(palette["background"]))
        painter.drawEllipse(box)
        pen = QPen(QColor(palette["text"] if self.close_hovered else palette["text_secondary"]), 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        inset = 6.0
        left, right = box.left() + inset, box.right() - inset
        top, bottom = box.top() + inset, box.bottom() - inset
        painter.drawLine(QPointF(left, top), QPointF(right, bottom))
        painter.drawLine(QPointF(right, top), QPointF(left, bottom))

    def _paint_add(self, painter: QPainter) -> None:
        palette = theme.PALETTE
        box = self.add_rect().adjusted(0.5, 0.5, -0.5, -0.5)
        hovered = self.add_hovered
        painter.setPen(QPen(QColor(palette["accent"] if hovered else palette["border_strong"]), 1.0))
        painter.setBrush(QColor(palette["surface"] if hovered else palette["background"]))
        painter.drawEllipse(box)
        pen = QPen(QColor(palette["accent"] if hovered else palette["text_secondary"]), 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        center = box.center()
        arm = 5.0
        painter.drawLine(QPointF(center.x() - arm, center.y()), QPointF(center.x() + arm, center.y()))
        painter.drawLine(QPointF(center.x(), center.y() - arm), QPointF(center.x(), center.y() + arm))

    def _track_hover(self, pos: QPointF) -> None:
        hovered = self.card_rect().contains(pos)
        close_hovered = self.close_rect().contains(pos)
        add_hovered = self.add_visible() and self.add_rect().contains(pos)
        state = (hovered, close_hovered, add_hovered)
        if state == (self.hovered, self.close_hovered, self.add_hovered):
            return
        self.hovered, self.close_hovered, self.add_hovered = state
        self.setToolTip(tr("map.add_tip") if add_hovered else self.page_tip)
        self.update()

    def hoverEnterEvent(self, event) -> None:
        self._track_hover(event.pos())

    def hoverMoveEvent(self, event) -> None:
        self._track_hover(event.pos())

    def hoverLeaveEvent(self, event) -> None:
        self.hovered = False
        self.close_hovered = False
        self.add_hovered = False
        self.setToolTip(self.page_tip)
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        event.accept()
        self._press_screen = event.screenPos()
        self._press_offset = self.pos() - event.scenePos()
        self._press_on_close = self.close_visible() and self.close_rect().contains(event.pos())
        self._press_on_add = self.add_visible() and self.add_rect().contains(event.pos())
        self.dragging = False

    def mouseMoveEvent(self, event) -> None:
        if self._press_screen is None or self._press_on_close or self._press_on_add:
            return
        if not self.dragging:
            if (event.screenPos() - self._press_screen).manhattanLength() <= CLICK_THRESHOLD:
                return
            self.dragging = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.update()
        target = event.scenePos() + self._press_offset
        self.setPos(target)
        self.moved.emit(self.node_id, target.x(), target.y())

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._press_screen is None:
            return
        press = self._press_screen
        on_close = self._press_on_close
        on_add = self._press_on_add
        was_dragging = self.dragging
        self._press_screen = None
        self._press_on_close = False
        self._press_on_add = False
        self.dragging = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update()
        if was_dragging:
            return
        if on_close:
            if self.close_rect().contains(event.pos()):
                self.close_requested.emit(self.node_id)
            return
        if on_add:
            if self.add_visible() and self.add_rect().contains(event.pos()):
                self.add_requested.emit(self.node_id)
            return
        if (event.screenPos() - press).manhattanLength() <= CLICK_THRESHOLD:
            self.clicked.emit(self.node_id)

class EdgeItem(QGraphicsItem):
    def __init__(self, start: QPointF, end: QPointF):
        super().__init__()
        self.setZValue(0)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.start = start
        self.end = end
        self._curve = QPainterPath()
        self._arrow = QPolygonF()
        self._build()

    def set_endpoints(self, start: QPointF, end: QPointF) -> None:
        if start == self.start and end == self.end:
            return
        self.prepareGeometryChange()
        self.start, self.end = start, end
        self._build()
        self.update()

    def _build(self) -> None:
        start, end = self.start, self.end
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

    def shape(self) -> QPainterPath:
        stroker = QPainterPathStroker()
        stroker.setWidth(EDGE_HIT_WIDTH)
        return stroker.createStroke(self._curve)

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
    new_page_requested = Signal(QPointF)
    child_page_requested = Signal(int)

    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.setObjectName("MapView")
        self._manager = manager
        self._nodes: dict[int, NodeItem] = {}
        self._edges: dict[int, EdgeItem] = {}
        self._parent_ids: set[int] = set()
        self._pan_last: QPoint | None = None
        self._fresh: set[int] = set()
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(SPIN_INTERVAL_MS)
        self._spin_timer.timeout.connect(self._spin)

        scene = QGraphicsScene(self)
        scene.setSceneRect(-SCENE_EXTENT, -SCENE_EXTENT, 2 * SCENE_EXTENT, 2 * SCENE_EXTENT)
        self.setScene(scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        theme.notifier.changed.connect(self._on_theme_changed)
        manager.page_opened.connect(self._on_graph_changed)
        manager.page_closed.connect(self._on_graph_changed)
        manager.node_changed.connect(self._on_graph_changed)
        manager.active_changed.connect(self._on_graph_changed)
        manager.icon_changed.connect(self._on_node_state_changed)
        manager.load_started.connect(self._on_node_state_changed)
        manager.load_finished.connect(self._on_node_state_changed)

    @property
    def zoom(self) -> float:
        return self.transform().m11()

    def node_items(self) -> dict[int, NodeItem]:
        return dict(self._nodes)

    def edge_count(self) -> int:
        return len(self._edges)

    def item_for(self, node_id: int) -> NodeItem | None:
        return self._nodes.get(node_id)

    def drawBackground(self, painter: QPainter, rect: QRectF) -> None:
        painter.fillRect(rect, QColor(theme.PALETTE["background"]))
        zoom = self.zoom
        step, fade = grid_plan(zoom)
        radius = grid_dot_radius(zoom)
        transform = painter.worldTransform()
        painter.save()
        painter.resetTransform()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(theme.PALETTE["map_grid"])
        pen = QPen(color, 2.0 * radius)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        if fade > 0.0:
            faded = QColor(color)
            faded.setAlphaF(fade)
            pen.setColor(faded)
            painter.setPen(pen)
            painter.drawPoints(grid_points(rect, step / 2, transform, skip_coarse=True))
            pen.setColor(color)
        painter.setPen(pen)
        painter.drawPoints(grid_points(rect, step, transform))
        painter.restore()

    def _on_theme_changed(self) -> None:
        for item in self.scene().items():
            item.update()
        self.viewport().update()

    def add_button_pos(self, node_id: int) -> QPoint:
        item = self._nodes[node_id]
        return self.mapFromScene(item.mapToScene(item.add_rect().center()))

    def close_button_pos(self, node_id: int) -> QPoint:
        item = self._nodes[node_id]
        return self.mapFromScene(item.mapToScene(item.close_rect().center()))

    def open(self) -> None:
        graph = self._manager.graph
        self._fresh = {node.id for node in graph.nodes() if node.unseen}
        self._manager.mark_all_seen()
        self.resetTransform()
        self.refresh()
        active = self._nodes.get(self._manager.graph.active_id)
        if active is not None:
            self.centerOn(active.pos())
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def refresh(self) -> None:
        graph = self._manager.graph
        nodes = {node.id: node for node in graph.nodes()}
        scene = self.scene()
        self._parent_ids = {node.parent_id for node in nodes.values() if node.parent_id is not None}

        for node_id in [i for i in self._nodes if i not in nodes]:
            scene.removeItem(self._nodes.pop(node_id))
        for node in nodes.values():
            item = self._nodes.get(node.id)
            if item is None:
                item = NodeItem(node.id)
                item.clicked.connect(self.node_activated)
                item.moved.connect(self._on_item_moved)
                item.close_requested.connect(self._manager.close_page)
                item.add_requested.connect(self.child_page_requested)
                scene.addItem(item)
                self._nodes[node.id] = item
            self._apply_node(item, node)

        children = {node.id: node for node in nodes.values() if node.parent_id is not None}
        for child_id in [i for i in self._edges if i not in children]:
            scene.removeItem(self._edges.pop(child_id))
        for child_id, node in children.items():
            start, end = self._edge_points(node.parent_id, child_id)
            edge = self._edges.get(child_id)
            if edge is None:
                edge = EdgeItem(start, end)
                scene.addItem(edge)
                self._edges[child_id] = edge
            else:
                edge.set_endpoints(start, end)
        self._sync_spinner()
        self.clamp_pan()

    def _apply_node(self, item: NodeItem, node: PageNode) -> None:
        manager = self._manager
        item.apply(
            node,
            node.id == manager.graph.active_id,
            icon=manager.icon_of(node.id),
            loading=manager.is_loading(node.id),
            fresh=node.id in self._fresh,
            has_children=node.id in self._parent_ids,
        )

    def _sync_spinner(self) -> None:
        wanted = self.isVisible() and any(item.loading for item in self._nodes.values())
        if wanted and not self._spin_timer.isActive():
            self._spin_timer.start()
        elif not wanted and self._spin_timer.isActive():
            self._spin_timer.stop()

    def _spin(self) -> None:
        for item in self._nodes.values():
            if item.loading:
                item.spinner.advance_angle()

    def _on_node_state_changed(self, node_id: int, *_args) -> None:
        if not self.isVisible():
            return
        item = self._nodes.get(node_id)
        if item is not None and node_id in self._manager.graph:
            self._apply_node(item, self._manager.graph.get(node_id))
        self._sync_spinner()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_spinner()

    def hideEvent(self, event) -> None:
        self._spin_timer.stop()
        super().hideEvent(event)

    def _edge_points(self, parent_id: int, child_id: int) -> tuple[QPointF, QPointF]:
        parent, child = self._nodes[parent_id], self._nodes[child_id]
        return (
            QPointF(parent.x() + CARD_W / 2, parent.y()),
            QPointF(child.x() - CARD_W / 2, child.y()),
        )

    def _on_graph_changed(self, *_args) -> None:
        if self.isVisible():
            self.refresh()

    def _on_item_moved(self, node_id: int, x: float, y: float) -> None:
        graph = self._manager.graph
        self._manager.move_node(node_id, x, y)
        for child_id, edge in self._edges.items():
            parent_id = graph.get(child_id).parent_id
            if node_id in (child_id, parent_id):
                edge.set_endpoints(*self._edge_points(parent_id, child_id))

    def node_at(self, pos: QPoint) -> NodeItem | None:
        for item in self.items(pos):
            if isinstance(item, NodeItem):
                return item
        return None

    def zoom_by(self, steps: float, anchor: QPoint | None = None) -> None:
        current = self.zoom
        target = min(MAX_ZOOM, max(MIN_ZOOM, current * ZOOM_STEP**steps))
        factor = target / current
        if abs(factor - 1.0) < 1e-9:
            return
        if anchor is None:
            anchor = self.viewport().rect().center()
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        before = self.mapToScene(anchor)
        self.scale(factor, factor)
        after = self.mapToScene(anchor)
        shift = after - before
        self.translate(shift.x(), shift.y())
        self.clamp_pan()

    def content_bounds(self) -> QRectF | None:
        bounds: QRectF | None = None
        for item in self._nodes.values():
            rect = item.mapRectToScene(item.card_rect())
            bounds = rect if bounds is None else bounds.united(rect)
        return bounds

    def clamp_pan(self) -> None:
        bounds = self.content_bounds()
        if bounds is None:
            return
        zoom = self.zoom
        view = self.viewport()
        reach_x = max(0.0, view.width() / zoom / 2 - PAN_KEEP_VISIBLE / zoom)
        reach_y = max(0.0, view.height() / zoom / 2 - PAN_KEEP_VISIBLE / zoom)
        limit = bounds.adjusted(-reach_x, -reach_y, reach_x, reach_y)
        center = self.mapToScene(view.rect().center())
        clamped = QPointF(
            min(max(center.x(), limit.left()), limit.right()),
            min(max(center.y(), limit.top()), limit.bottom()),
        )
        if abs(clamped.x() - center.x()) > 0.5 or abs(clamped.y() - center.y()) > 0.5:
            self.centerOn(clamped)

    def reset_zoom(self) -> None:
        center = self.mapToScene(self.viewport().rect().center())
        self.resetTransform()
        self.centerOn(center)
        self.clamp_pan()

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            event.ignore()
            return
        self.zoom_by(delta / 120.0, event.position().toPoint())
        event.accept()

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.node_at(event.position().toPoint()) is None:
            self._pan_last = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._pan_last is not None:
            current = event.position().toPoint()
            delta = current - self._pan_last
            self._pan_last = current
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            self.clamp_pan()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._pan_last is not None and event.button() == Qt.MouseButton.LeftButton:
            self._pan_last = None
            self.viewport().unsetCursor()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton and self.node_at(pos) is None:
            self.new_page_requested.emit(self.mapToScene(pos))
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def build_node_menu(self, node_id: int) -> QMenu:
        menu = QMenu(self)
        menu.addAction(tr("map.open"), lambda: self.node_activated.emit(node_id))
        menu.addAction(tr("map.close"), lambda: self._manager.close_page(node_id))
        return menu

    def build_background_menu(self, scene_pos: QPointF) -> QMenu:
        menu = QMenu(self)
        menu.addAction(tr("map.new_page"), lambda: self.new_page_requested.emit(scene_pos))
        return menu

    def contextMenuEvent(self, event) -> None:
        item = self.node_at(event.pos())
        if item is not None:
            menu = self.build_node_menu(item.node_id)
        else:
            menu = self.build_background_menu(self.mapToScene(event.pos()))
        menu.exec(event.globalPos())
        event.accept()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.back_requested.emit()
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_by(1)
        elif key == Qt.Key.Key_Minus:
            self.zoom_by(-1)
        elif key == Qt.Key.Key_0:
            self.reset_zoom()
        else:
            super().keyPressEvent(event)
            return
        event.accept()
