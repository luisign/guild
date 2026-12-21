import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication
from guild.core import map_layout
from guild.core.page_manager import PageManager
from guild.ui import theme
from guild.ui.main_window import MainWindow
from guild.ui.map_view import ADD_GAP, ADD_SIZE, CLICK_THRESHOLD, MapView
from guild.i18n import tr
from tests.helpers import show_and_settle, wait_until

LEFT = Qt.MouseButton.LeftButton
NO_MOD = Qt.KeyboardModifier.NoModifier

@pytest.fixture(params=[True, False], ids=["effects", "flat"])
def setup(app, request, monkeypatch):
    if not request.param:
        monkeypatch.setenv("GUILD_NO_EFFECTS", "1")
    manager = PageManager()
    view = MapView(manager)
    view.resize(900, 600)
    root = manager.open_page("about:blank", load=False)
    child = manager.open_page("about:blank", parent_id=root, load=False)
    view.show()
    QTest.qWait(100)
    view.open()
    yield manager, view, root, child
    view.close()
    manager.stack.close()

def vp(view):
    return view.viewport()

def card_point(view, node_id, dx=0, dy=0):
    return view.mapFromScene(view.item_for(node_id).pos()) + QPoint(dx, dy)

def hover(view, point):
    QTest.mouseMove(vp(view), QPoint(5, 5))
    QTest.mouseMove(vp(view), point)
    QTest.qWait(20)

def move_pressed(view, point):
    QTest.mouseMove(vp(view), point)
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(point),
        vp(view).mapToGlobal(QPointF(point)),
        Qt.MouseButton.NoButton,
        LEFT,
        NO_MOD,
    )
    QApplication.sendEvent(vp(view), event)

def click(view, point):
    QTest.mousePress(vp(view), LEFT, NO_MOD, point)
    QTest.mouseRelease(vp(view), LEFT, NO_MOD, point)

def pixel(view, point) -> QColor:
    return QColor(view.viewport().grab().toImage().pixel(point))

def test_pages_without_children_have_the_button_and_pages_with_children_do_not(setup):
    manager, view, root, child = setup
    assert view.item_for(child).add_visible()
    assert not view.item_for(root).add_visible()

def test_a_root_page_without_children_has_the_button(setup):
    manager, view, root, child = setup
    lone = manager.open_page("about:blank", load=False)
    view.refresh()
    assert view.item_for(lone).add_visible()

def test_the_button_comes_back_when_the_last_child_is_closed(setup):
    manager, view, root, child = setup
    manager.close_page(child)
    view.refresh()
    assert view.item_for(root).add_visible()

def test_the_button_goes_away_when_a_page_gets_its_first_child(setup):
    manager, view, root, child = setup
    manager.open_page("about:blank", parent_id=child, load=False)
    view.refresh()
    assert not view.item_for(child).add_visible()
    assert not view.item_for(root).add_visible()

def test_closing_one_of_two_children_keeps_the_parent_without_the_button(setup):
    manager, view, root, child = setup
    other = manager.open_page("about:blank", parent_id=root, load=False)
    manager.close_page(other)
    view.refresh()
    assert not view.item_for(root).add_visible()

def test_the_button_sits_outside_the_card_on_the_right_and_is_centered(setup):
    manager, view, root, child = setup
    item = view.item_for(child)
    card, button = item.card_rect(), item.add_rect()
    assert button.left() == card.right() + ADD_GAP
    assert button.width() == button.height() == ADD_SIZE
    assert button.center().y() == card.center().y()
    assert not card.intersects(button)

def test_the_button_does_not_reach_where_a_child_would_be_placed(setup):
    manager, view, root, child = setup
    item = view.item_for(child)
    next_child_left = map_layout.H - map_layout.CARD_W / 2
    assert item.add_rect().right() < next_child_left

def test_the_button_is_inside_the_painted_area_of_the_item(setup):
    manager, view, root, child = setup
    item = view.item_for(child)
    assert item.boundingRect().contains(item.add_rect().adjusted(-1, -1, 1, 1))

def test_the_hit_area_covers_the_card_and_the_button_but_not_the_gap(setup):
    manager, view, root, child = setup
    item = view.item_for(child)
    shape = item.shape()
    assert shape.contains(QPointF(0, 0))
    assert shape.contains(item.add_rect().center())
    gap = QPointF(item.card_rect().right() + ADD_GAP / 2, 0)
    assert not shape.contains(gap)

def test_a_page_with_children_has_no_hit_area_where_the_button_would_be(setup):
    manager, view, root, child = setup
    item = view.item_for(root)
    assert not item.shape().contains(item.add_rect().center())
    assert view.node_at(view.add_button_pos(root)) is None

def test_clicking_the_button_asks_for_a_child_of_that_page(setup):
    manager, view, root, child = setup
    requested = QSignalSpy(view.child_page_requested)
    activated = QSignalSpy(view.node_activated)
    click(view, view.add_button_pos(child))
    assert requested.count() == 1
    assert requested.at(0) == [child]
    assert activated.count() == 0

def test_clicking_the_button_does_not_move_the_page(setup):
    manager, view, root, child = setup
    before = (view.item_for(child).x(), view.item_for(child).y())
    click(view, view.add_button_pos(child))
    assert (view.item_for(child).x(), view.item_for(child).y()) == before

def test_clicking_where_the_button_would_be_on_a_page_with_children_does_nothing(setup):
    manager, view, root, child = setup
    requested = QSignalSpy(view.child_page_requested)
    activated = QSignalSpy(view.node_activated)
    click(view, view.add_button_pos(root))
    assert requested.count() == 0
    assert activated.count() == 0

def test_pressing_the_button_and_releasing_elsewhere_does_nothing(setup):
    manager, view, root, child = setup
    requested = QSignalSpy(view.child_page_requested)
    start = view.add_button_pos(child)
    away = start + QPoint(0, 120)
    QTest.mousePress(vp(view), LEFT, NO_MOD, start)
    move_pressed(view, away)
    QTest.mouseRelease(vp(view), LEFT, NO_MOD, away)
    assert requested.count() == 0
    assert (view.item_for(child).x(), view.item_for(child).y()) == (map_layout.H, 0.0)

def test_pressing_the_button_does_not_drag_the_page_even_with_small_moves(setup):
    manager, view, root, child = setup
    start = view.add_button_pos(child)
    end = start + QPoint(int(CLICK_THRESHOLD) + 10, 0)
    QTest.mousePress(vp(view), LEFT, NO_MOD, start)
    move_pressed(view, end)
    QTest.mouseRelease(vp(view), LEFT, NO_MOD, end)
    assert not view.item_for(child).dragging
    assert view.item_for(child).x() == map_layout.H

def test_the_right_button_on_the_plus_does_nothing(setup):
    manager, view, root, child = setup
    requested = QSignalSpy(view.child_page_requested)
    point = view.add_button_pos(child)
    QTest.mouseClick(vp(view), Qt.MouseButton.RightButton, NO_MOD, point)
    assert requested.count() == 0

def test_clicking_the_card_still_activates_the_page(setup):
    manager, view, root, child = setup
    requested = QSignalSpy(view.child_page_requested)
    activated = QSignalSpy(view.node_activated)
    click(view, card_point(view, child, -60, 0))
    assert activated.count() == 1
    assert requested.count() == 0

def test_dragging_the_card_still_moves_the_page(setup):
    manager, view, root, child = setup
    requested = QSignalSpy(view.child_page_requested)
    start = card_point(view, child, -60, 0)
    QTest.mousePress(vp(view), LEFT, NO_MOD, start)
    move_pressed(view, start + QPoint(0, 60))
    move_pressed(view, start + QPoint(0, 120))
    QTest.mouseRelease(vp(view), LEFT, NO_MOD, start + QPoint(0, 120))
    assert view.item_for(child).y() > 50
    assert requested.count() == 0

def test_hovering_the_button_highlights_it_without_highlighting_the_card(setup):
    manager, view, root, child = setup
    item = view.item_for(child)
    hover(view, view.add_button_pos(child))
    assert item.add_hovered
    assert not item.hovered
    assert not item.close_visible()
    assert item.toolTip() == tr("map.add_tip")

def test_hovering_the_card_highlights_the_card_and_not_the_button(setup):
    manager, view, root, child = setup
    item = view.item_for(child)
    hover(view, card_point(view, child, -60, 0))
    assert item.hovered
    assert not item.add_hovered
    assert item.toolTip() == item.page_tip != tr("map.add_tip")

def test_leaving_the_item_clears_every_hover_state(setup):
    manager, view, root, child = setup
    item = view.item_for(child)
    hover(view, view.add_button_pos(child))
    hover(view, QPoint(10, 10))
    assert not (item.hovered or item.add_hovered or item.close_hovered)
    assert item.toolTip() == item.page_tip

def test_the_page_tooltip_is_not_replaced_by_the_button_tip_once_the_page_has_children(setup):
    manager, view, root, child = setup
    item = view.item_for(child)
    hover(view, view.add_button_pos(child))
    manager.open_page("about:blank", parent_id=child, load=False)
    view.refresh()
    assert not item.add_hovered
    assert item.toolTip() == item.page_tip

def test_the_button_is_drawn_next_to_the_card(setup):
    manager, view, root, child = setup
    center = view.add_button_pos(child)
    plus = pixel(view, center)
    inside = pixel(view, center + QPoint(5, 5))
    assert abs(inside.lightness() - QColor(theme.PALETTE["background"]).lightness()) <= 2
    assert plus.lightness() < inside.lightness() - 20

def test_the_button_is_not_drawn_on_a_page_with_children(setup):
    manager, view, root, child = setup
    center = view.add_button_pos(root)
    empty = pixel(view, center + QPoint(0, 60))
    assert pixel(view, center + QPoint(5, 5)) == empty
    assert pixel(view, center + QPoint(5, -5)) == empty

def test_the_drawing_of_the_button_disappears_when_the_page_gets_a_child(setup):
    manager, view, root, child = setup
    center = view.add_button_pos(child)
    empty = pixel(view, center + QPoint(0, 60))
    assert pixel(view, center + QPoint(5, 5)) != empty
    manager.open_page("about:blank", parent_id=child, load=False)
    view.refresh()
    QTest.qWait(30)
    assert pixel(view, center + QPoint(5, 5)) == empty

def test_the_drawing_of_the_button_comes_back_when_the_last_child_is_closed(setup):
    manager, view, root, child = setup
    center = view.add_button_pos(root)
    empty = pixel(view, center + QPoint(0, 60))
    assert pixel(view, center + QPoint(5, 5)) == empty
    manager.close_page(child)
    view.refresh()
    QTest.qWait(30)
    assert pixel(view, center + QPoint(5, 5)) != empty

def test_the_hovered_button_is_darker_and_filled_with_the_surface_color(setup):
    manager, view, root, child = setup
    center = view.add_button_pos(child)
    resting_plus = pixel(view, center)
    resting_fill = pixel(view, center + QPoint(5, 5))
    hover(view, center)
    assert pixel(view, center).lightness() < resting_plus.lightness()
    assert pixel(view, center + QPoint(5, 5)).lightness() > resting_fill.lightness()

def test_double_clicking_the_plus_does_not_ask_for_a_loose_page(setup):
    manager, view, root, child = setup
    loose = QSignalSpy(view.new_page_requested)
    QTest.mouseDClick(vp(view), LEFT, NO_MOD, view.add_button_pos(child))
    assert loose.count() == 0

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    win.activateWindow()
    yield win
    win.close()
    win.deleteLater()
    QTest.qWait(50)

def open_map_with_leaf(window):
    leaf = window.manager.graph.active_id
    window.open_map()
    QTest.qWait(50)
    return leaf

def click_plus(window, node_id):
    view = window.map_view
    QTest.mouseClick(view.viewport(), LEFT, NO_MOD, view.add_button_pos(node_id))

def test_clicking_the_plus_opens_a_blank_page_connected_to_that_page(window):
    leaf = open_map_with_leaf(window)
    graph = window.manager.graph
    before = len(graph)
    click_plus(window, leaf)
    assert len(graph) == before + 1
    new = graph.active
    assert new.id != leaf
    assert new.parent_id == leaf
    assert new.url == "about:blank"

def test_the_new_page_appears_to_the_right_of_its_parent(window):
    leaf = open_map_with_leaf(window)
    graph = window.manager.graph
    parent = graph.get(leaf)
    click_plus(window, leaf)
    new = graph.active
    assert (new.x, new.y) == (parent.x + map_layout.H, parent.y)

def test_the_new_page_is_moved_when_the_spot_is_taken(window):
    leaf = open_map_with_leaf(window)
    graph = window.manager.graph
    parent = graph.get(leaf)
    window.manager.open_page("about:blank", load=False, activate=False, position=(parent.x + map_layout.H, parent.y))
    window.open_map()
    window.map_view.refresh()
    click_plus(window, leaf)
    new = graph.active
    assert new.parent_id == leaf
    assert (new.x, new.y) == (parent.x + map_layout.H, parent.y + map_layout.V)

def test_the_plus_leaves_the_map_and_focuses_the_address_bar(window):
    leaf = open_map_with_leaf(window)
    assert window.in_map_mode
    click_plus(window, leaf)
    assert not window.in_map_mode
    assert wait_until(lambda: window.address.hasFocus())

def test_the_new_page_is_the_active_one_and_the_old_page_keeps_its_place(window):
    leaf = open_map_with_leaf(window)
    graph = window.manager.graph
    before = (graph.get(leaf).x, graph.get(leaf).y)
    click_plus(window, leaf)
    assert graph.active_id != leaf
    assert (graph.get(leaf).x, graph.get(leaf).y) == before

def test_the_plus_creates_exactly_one_page_per_click(window):
    leaf = open_map_with_leaf(window)
    count = len(window.manager.graph)
    click_plus(window, leaf)
    QTest.qWait(100)
    assert len(window.manager.graph) == count + 1

def test_pages_can_be_chained_with_the_plus(window):
    first = open_map_with_leaf(window)
    click_plus(window, first)
    second = window.manager.graph.active_id
    window.open_map()
    QTest.qWait(50)
    assert not window.map_view.item_for(first).add_visible()
    assert window.map_view.item_for(second).add_visible()
    click_plus(window, second)
    third = window.manager.graph.active
    assert third.parent_id == second
    assert window.manager.graph.get(second).parent_id == first

@pytest.mark.parametrize(("code", "expected"), [("pt-BR", "Nova página conectada"), ("en", "New connected page"), ("es", "Nueva página conectada")])
def test_the_add_button_tooltip_follows_the_language(setup, code, expected):
    from guild import i18n

    i18n.set_language(code)
    manager, view, root, child = setup
    item = view.item_for(child)
    hover(view, view.add_button_pos(child))
    assert item.add_hovered
    assert item.toolTip() == expected
