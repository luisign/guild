import itertools
import random
import time

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtTest import QSignalSpy, QTest

from guild.core import map_layout
from guild.core.navigation_graph import NavigationGraph
from guild.ui.map_view import MIN_ZOOM, MapView

NODE_COUNT = 50

class FakeManager(QObject):
    active_changed = Signal(int, object)
    page_opened = Signal(int)
    page_closed = Signal(int)
    node_changed = Signal(int)
    icon_changed = Signal(int)
    load_started = Signal(int)
    load_finished = Signal(int, bool)
    unseen_changed = Signal()

    def __init__(self):
        super().__init__()
        self.graph = NavigationGraph()
        self.loading: set[int] = set()

    def icon_of(self, node_id: int) -> QIcon:
        return QIcon()

    def is_loading(self, node_id: int) -> bool:
        return node_id in self.loading

    def mark_all_seen(self) -> None:
        self.graph.mark_all_seen()

    def move_node(self, node_id: int, x: float, y: float) -> None:
        self.graph.move(node_id, x, y)

    def close_page(self, node_id: int) -> None:
        self.graph.close(node_id)

def build_manager(count: int = NODE_COUNT) -> FakeManager:
    rng = random.Random(7)
    manager = FakeManager()
    graph = manager.graph
    nodes = [graph.create(url="https://site0.exemplo.com/", activate=True)]
    for i in range(1, count):
        if i % 17 == 0:
            node = graph.create(url=f"https://site{i}.exemplo.com/")
        else:
            parent = rng.choice(nodes[-8:])
            node = graph.create(parent_id=parent.id, url=f"https://site{i}.exemplo.com/p", activate=False)
        nodes.append(node)
    for node in nodes:
        graph.update(node.id, title=f"Título comprido da página número {node.id} do site de teste")
    return manager

@pytest.fixture
def crowded(app):
    manager = build_manager()
    view = MapView(manager)
    view.resize(1200, 800)
    view.show()
    QTest.qWait(100)
    view.open()
    yield manager, view
    view.close()

def timed(function, *args) -> float:
    start = time.perf_counter()
    function(*args)
    return time.perf_counter() - start

def card_rect(item) -> QRectF:
    return item.mapRectToScene(item.card_rect())

def test_fifty_nodes_are_all_drawn_with_their_connections(crowded):
    manager, view = crowded
    graph = manager.graph
    assert len(view.node_items()) == NODE_COUNT
    children = [n for n in graph.nodes() if n.parent_id is not None]
    assert view.edge_count() == len(children)
    assert all(item.title for item in view.node_items().values())

def test_no_cards_overlap_with_fifty_nodes(crowded):
    manager, view = crowded
    rects = {i: card_rect(item) for i, item in view.node_items().items()}
    for (a, first), (b, second) in itertools.combinations(rects.items(), 2):
        assert not first.intersects(second), (a, b)

def test_fifty_nodes_fit_in_the_window_at_minimum_zoom(crowded):
    manager, view = crowded
    view.zoom_by(-100)
    assert view.zoom == pytest.approx(MIN_ZOOM)
    bounds = QRectF()
    for item in view.node_items().values():
        bounds = bounds.united(card_rect(item))
    view.centerOn(bounds.center())
    visible = view.mapToScene(view.viewport().rect()).boundingRect()
    assert visible.contains(bounds)

def test_clicking_works_on_the_right_card_when_zoomed_out(crowded):
    manager, view = crowded
    view.zoom_by(-100)
    spy = QSignalSpy(view.node_activated)
    chosen = sorted(manager.graph.nodes(), key=lambda n: n.id)[30]
    item = view.item_for(chosen.id)
    point = view.mapFromScene(item.pos())
    if not view.viewport().rect().contains(point):
        view.centerOn(item)
        point = view.mapFromScene(item.pos())
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    assert spy.count() == 1 and spy.at(0)[0] == chosen.id

def test_opening_and_refreshing_are_fast(crowded):
    manager, view = crowded
    assert timed(view.open) < 0.5
    assert max(timed(view.refresh) for _ in range(5)) < 0.2

def test_painting_stays_fast_at_every_zoom(crowded):
    manager, view = crowded
    view.grab()
    for steps in (0, -3, -100, 100):
        view.resetTransform()
        view.zoom_by(steps)
        times = sorted(timed(view.grab) for _ in range(5))
        assert times[len(times) // 2] < 0.5, (steps, times)

def test_panning_and_dragging_with_fifty_nodes_is_smooth(crowded):
    manager, view = crowded
    bar = view.horizontalScrollBar()

    def pan():
        for _ in range(30):
            bar.setValue(bar.value() + 25)
            view.grab()

    assert timed(pan) < 3.0
    target = view.item_for(sorted(manager.graph.nodes(), key=lambda n: n.id)[10].id)

    def drag():
        for step in range(30):
            target.setPos(target.x() + 3, target.y() + 2)
            view._on_item_moved(target.node_id, target.x(), target.y())

    assert timed(drag) < 1.0

def test_state_changes_on_many_loading_pages_stay_cheap(crowded):
    manager, view = crowded
    ids = [n.id for n in manager.graph.nodes()]
    manager.loading.update(ids)
    for node_id in ids:
        manager.load_started.emit(node_id)
    assert all(item.loading for item in view.node_items().values())
    assert view._spin_timer.isActive()
    assert timed(view._spin) < 0.1
    start = time.perf_counter()
    manager.loading.clear()
    for node_id in ids:
        manager.load_finished.emit(node_id, True)
    assert time.perf_counter() - start < 0.5
    assert not any(item.loading for item in view.node_items().values())
    assert not view._spin_timer.isActive()

def test_layout_of_a_fifty_node_graph_has_no_overlaps_in_the_model():
    manager = build_manager()
    nodes = manager.graph.nodes()
    for first, second in itertools.combinations(nodes, 2):
        clear = abs(first.x - second.x) >= map_layout.CARD_W or abs(first.y - second.y) >= map_layout.CARD_H
        assert clear, (first.id, second.id)
