import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QSignalSpy, QTest

from guild.core import map_layout
from guild.core.page_manager import PageManager
from guild.ui.map_view import CLICK_THRESHOLD, EdgeItem, MapView
from tests.helpers import wait_until

@pytest.fixture
def setup(app):
    manager = PageManager()
    view = MapView(manager)
    view.resize(900, 600)
    manager.open_page("about:blank", load=False)
    view.show()
    QTest.qWait(100)
    view.refresh()
    yield manager, view
    view.close()
    manager.stack.close()

def label(manager, node_id, title, url):
    manager.graph.update(node_id, title=title, url=url)

def scene_to_view(view, item):
    return view.mapFromScene(item.pos())

def test_one_item_per_node_with_title_and_domain(setup):
    manager, view = setup
    root = manager.current_id
    label(manager, root, "Início", "https://www.exemplo.com/a")
    child = manager.open_page("about:blank", parent_id=root, load=False)
    label(manager, child, "", "https://docs.exemplo.org/x")
    view.refresh()
    items = view.node_items()
    assert set(items) == {root, child}
    assert (items[root].title, items[root].domain) == ("Início", "exemplo.com")
    assert (items[child].title, items[child].domain) == ("docs.exemplo.org", "docs.exemplo.org")

def test_blank_page_uses_default_title_without_domain(setup):
    manager, view = setup
    item = view.item_for(manager.current_id)
    assert item.title == "Nova página" and item.domain == ""

def test_items_sit_at_the_node_positions(setup):
    manager, view = setup
    root = manager.current_id
    child = manager.open_page("about:blank", parent_id=root, load=False)
    view.refresh()
    for node in manager.graph.nodes():
        item = view.item_for(node.id)
        assert (item.x(), item.y()) == (node.x, node.y)
    assert view.item_for(child).x() == map_layout.H

def test_one_edge_per_child_and_edges_follow_closures(setup):
    manager, view = setup
    root = manager.current_id
    middle = manager.open_page("about:blank", parent_id=root, load=False)
    leaf = manager.open_page("about:blank", parent_id=middle, load=False)
    manager.open_page("about:blank")
    view.refresh()
    assert view.edge_count() == 2
    manager.close_page(middle)
    assert wait_until(lambda: middle not in view.node_items())
    assert view.edge_count() == 1
    assert sum(isinstance(item, EdgeItem) for item in view.scene().items()) == 1
    assert leaf in view.node_items()

def test_active_flag_follows_the_active_page(setup):
    manager, view = setup
    first = manager.current_id
    second = manager.open_page("about:blank", parent_id=first, load=False)
    assert view.item_for(second).active and not view.item_for(first).active
    manager.activate(first)
    assert view.item_for(first).active and not view.item_for(second).active

def test_hidden_map_does_not_refresh_until_opened(setup):
    manager, view = setup
    view.hide()
    child = manager.open_page("about:blank", parent_id=manager.current_id, load=False)
    assert view.item_for(child) is None
    view.show()
    view.open()
    assert view.item_for(child) is not None

def test_node_title_change_reaches_the_map(setup):
    manager, view = setup
    node = manager.current_id
    label(manager, node, "Novo título", "https://exemplo.com/")
    manager.node_changed.emit(node)
    assert view.item_for(node).title == "Novo título"

def test_open_centers_the_active_node(setup):
    manager, view = setup
    root = manager.current_id
    manager.open_page("about:blank", parent_id=root, load=False)
    far = manager.open_page("about:blank", parent_id=None, load=False)
    manager.graph.move(far, 1800.0, 2600.0)
    view.refresh()
    view.open()
    centre = view.viewport().rect().center()
    point = scene_to_view(view, view.item_for(far))
    assert abs(point.x() - centre.x()) <= 2 and abs(point.y() - centre.y()) <= 2

def test_click_on_a_node_emits_its_id(setup):
    manager, view = setup
    root = manager.current_id
    child = manager.open_page("about:blank", parent_id=root, load=False)
    view.open()
    spy = QSignalSpy(view.node_activated)
    point = scene_to_view(view, view.item_for(root))
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    assert spy.count() == 1 and spy.at(0)[0] == root
    point = scene_to_view(view, view.item_for(child))
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    assert spy.count() == 2 and spy.at(1)[0] == child

def test_press_and_release_far_apart_is_not_a_click(setup):
    manager, view = setup
    view.open()
    spy = QSignalSpy(view.node_activated)
    start = scene_to_view(view, view.item_for(manager.current_id))
    QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseRelease(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        start + QPoint(int(CLICK_THRESHOLD) + 25, 0),
    )
    assert spy.count() == 0

def test_right_click_and_empty_background_do_not_activate(setup):
    manager, view = setup
    view.open()
    spy = QSignalSpy(view.node_activated)
    point = scene_to_view(view, view.item_for(manager.current_id))
    QTest.mouseClick(view.viewport(), Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, point)
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(5, 5))
    assert spy.count() == 0

def test_escape_requests_going_back(setup):
    manager, view = setup
    view.open()
    spy = QSignalSpy(view.back_requested)
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert spy.count() == 1

def luminance(image, x, y):
    colour = image.pixelColor(x, y)
    return (colour.red() + colour.green() + colour.blue()) / 3

def test_active_card_has_a_dark_border_and_others_a_light_one(setup):
    manager, view = setup
    first = manager.current_id
    second = manager.open_page("about:blank", parent_id=first, load=False)
    view.open()
    QTest.qWait(100)
    image = view.viewport().grab().toImage()
    ratio = image.devicePixelRatio()

    def top_edge(node_id):
        point = scene_to_view(view, view.item_for(node_id))
        return int(point.x() * ratio), int((point.y() - map_layout.CARD_H / 2 + 1) * ratio)

    ax, ay = top_edge(second)
    assert min(luminance(image, ax, ay + dy) for dy in (-1, 0, 1)) < 90
    px, py = top_edge(first)
    assert all(luminance(image, px, py + dy) > 190 for dy in (-1, 0, 1))
