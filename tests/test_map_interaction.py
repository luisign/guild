import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from guild.core import map_layout
from guild.core.page_manager import PageManager
from guild.ui.main_window import MainWindow
from guild.ui.map_view import CLICK_THRESHOLD, MAX_ZOOM, MIN_ZOOM, MapView
from tests.helpers import show_and_settle

LEFT = Qt.MouseButton.LeftButton
NO_MOD = Qt.KeyboardModifier.NoModifier

@pytest.fixture
def setup(app):
    manager = PageManager()
    view = MapView(manager)
    view.resize(900, 600)
    root = manager.open_page("about:blank", load=False)
    manager.open_page("about:blank", parent_id=root, load=False)
    view.show()
    QTest.qWait(100)
    view.open()
    yield manager, view
    view.close()
    manager.stack.close()

def vp(view):
    return view.viewport()

def card_point(view, node_id, dx=0, dy=0):
    item = view.item_for(node_id)
    return view.mapFromScene(item.pos()) + QPoint(dx, dy)

def press(view, point, button=LEFT):
    QTest.mousePress(vp(view), button, NO_MOD, point)

def move(view, point, buttons=LEFT):
    QTest.mouseMove(vp(view), point)
    if buttons is not None:
        event = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(point),
            vp(view).mapToGlobal(QPointF(point)),
            Qt.MouseButton.NoButton,
            buttons,
            NO_MOD,
        )
        QApplication.sendEvent(vp(view), event)

def release(view, point, button=LEFT):
    QTest.mouseRelease(vp(view), button, NO_MOD, point)

def drag(view, start, end, steps=4):
    press(view, start)
    for i in range(1, steps + 1):
        point = QPoint(
            start.x() + (end.x() - start.x()) * i // steps,
            start.y() + (end.y() - start.y()) * i // steps,
        )
        move(view, point)
    release(view, end)

def ids(manager):
    return [n.id for n in manager.graph.nodes()]

def pos_of(manager, node_id):
    node = manager.graph.get(node_id)
    return (node.x, node.y)

def test_dragging_a_card_moves_the_node_and_saves_the_position(setup):
    manager, view = setup
    child = ids(manager)[1]
    before = pos_of(manager, child)
    start = card_point(view, child)
    drag(view, start, start + QPoint(40, 70))
    assert pos_of(manager, child) == (before[0] + 40, before[1] + 70)
    item = view.item_for(child)
    assert (item.x(), item.y()) == pos_of(manager, child)

def test_dragging_does_not_activate_the_node(setup):
    manager, view = setup
    child = ids(manager)[1]
    spy = QSignalSpy(view.node_activated)
    start = card_point(view, child)
    drag(view, start, start + QPoint(30, 30))
    assert spy.count() == 0

def test_dragging_away_and_back_is_not_a_click(setup):
    manager, view = setup
    child = ids(manager)[1]
    spy = QSignalSpy(view.node_activated)
    start = card_point(view, child)
    press(view, start)
    move(view, start + QPoint(80, 40))
    move(view, start)
    release(view, start)
    assert spy.count() == 0

def test_movement_within_the_threshold_is_still_a_click(setup):
    manager, view = setup
    child = ids(manager)[1]
    before = pos_of(manager, child)
    spy = QSignalSpy(view.node_activated)
    start = card_point(view, child)
    press(view, start)
    move(view, start + QPoint(CLICK_THRESHOLD - 2, 0))
    release(view, start + QPoint(CLICK_THRESHOLD - 2, 0))
    assert spy.count() == 1
    assert pos_of(manager, child) == before

def test_dragging_moves_only_the_dragged_node(setup):
    manager, view = setup
    root, child = ids(manager)
    root_before = pos_of(manager, root)
    start = card_point(view, child)
    drag(view, start, start + QPoint(0, 90))
    assert pos_of(manager, root) == root_before
    assert pos_of(manager, child) != (260.0, 0.0)

def test_edges_follow_a_dragged_card(setup):
    manager, view = setup
    root, child = ids(manager)
    edge = view._edges[child]
    start_before = edge.start
    end_before = edge.end
    start = card_point(view, child)
    drag(view, start, start + QPoint(25, 60))
    assert edge.start == start_before
    assert edge.end == QPointF(end_before.x() + 25, end_before.y() + 60)

    root_start = card_point(view, root)
    drag(view, root_start, root_start + QPoint(-20, 15))
    assert edge.start == QPointF(start_before.x() - 20, start_before.y() + 15)

def test_dragged_position_survives_a_refresh(setup):
    manager, view = setup
    child = ids(manager)[1]
    start = card_point(view, child)
    drag(view, start, start + QPoint(50, -40))
    saved = pos_of(manager, child)
    assert saved != (260.0, 0.0)
    view.refresh()
    item = view.item_for(child)
    assert (item.x(), item.y()) == saved

def test_drag_while_zoomed_follows_the_mouse(setup):
    manager, view = setup
    child = ids(manager)[1]
    view.zoom_by(3)
    scale = view.zoom
    assert scale > 1.3
    before = pos_of(manager, child)
    start = card_point(view, child)
    drag(view, start, start + QPoint(60, 0))
    after = pos_of(manager, child)
    assert after[0] - before[0] == pytest.approx(60 / scale, abs=1.5)
    assert after[1] == before[1]

def test_right_button_does_not_drag_or_activate(setup):
    manager, view = setup
    child = ids(manager)[1]
    before = pos_of(manager, child)
    spy = QSignalSpy(view.node_activated)
    start = card_point(view, child)
    press(view, start, Qt.MouseButton.RightButton)
    move(view, start + QPoint(50, 50), buttons=Qt.MouseButton.RightButton)
    release(view, start + QPoint(50, 50), Qt.MouseButton.RightButton)
    assert spy.count() == 0
    assert pos_of(manager, child) == before

def test_wheel_zooms_in_and_out(setup):
    manager, view = setup
    assert view.zoom == pytest.approx(1.0)
    view.zoom_by(1)
    bigger = view.zoom
    assert bigger > 1.0
    view.zoom_by(-2)
    assert view.zoom < 1.0

def test_wheel_event_changes_the_zoom(setup):
    manager, view = setup
    point = QPointF(vp(view).rect().center())
    event = QWheelEvent(
        point,
        vp(view).mapToGlobal(point),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        NO_MOD,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(vp(view), event)
    assert view.zoom > 1.0

def test_zoom_is_limited(setup):
    manager, view = setup
    view.zoom_by(100)
    assert view.zoom == pytest.approx(MAX_ZOOM)
    view.zoom_by(-100)
    assert view.zoom == pytest.approx(MIN_ZOOM)

def test_zoom_keeps_the_point_under_the_mouse(setup):
    manager, view = setup
    anchor = QPoint(200, 150)
    before = view.mapToScene(anchor)
    view.zoom_by(2, anchor)
    after = view.mapToScene(anchor)
    assert after.x() == pytest.approx(before.x(), abs=1.5)
    assert after.y() == pytest.approx(before.y(), abs=1.5)

def test_zoom_does_not_change_node_positions(setup):
    manager, view = setup
    snapshot = [(n.id, n.x, n.y) for n in manager.graph.nodes()]
    view.zoom_by(3)
    view.zoom_by(-5)
    assert [(n.id, n.x, n.y) for n in manager.graph.nodes()] == snapshot

def test_keys_zoom_and_reset(setup):
    manager, view = setup
    QTest.keyClick(view, Qt.Key.Key_Plus)
    assert view.zoom > 1.0
    QTest.keyClick(view, Qt.Key.Key_Minus)
    QTest.keyClick(view, Qt.Key.Key_Minus)
    assert view.zoom < 1.0
    QTest.keyClick(view, Qt.Key.Key_0)
    assert view.zoom == pytest.approx(1.0)

def test_reset_keeps_the_view_center(setup):
    manager, view = setup
    start = QPoint(vp(view).width() - 40, vp(view).height() - 40)
    drag(view, start, start + QPoint(-120, -70))
    view.zoom_by(3, QPoint(200, 150))
    center = view.mapToScene(vp(view).rect().center())
    QTest.keyClick(view, Qt.Key.Key_0)
    after = view.mapToScene(vp(view).rect().center())
    assert view.zoom == pytest.approx(1.0)
    assert after.x() == pytest.approx(center.x(), abs=1.5)
    assert after.y() == pytest.approx(center.y(), abs=1.5)

def test_opening_the_map_resets_the_zoom(setup):
    manager, view = setup
    view.zoom_by(4)
    view.open()
    assert view.zoom == pytest.approx(1.0)

def empty_spot(view):
    return QPoint(vp(view).width() - 40, vp(view).height() - 40)

def test_dragging_the_background_pans_without_moving_nodes(setup):
    manager, view = setup
    snapshot = [(n.id, n.x, n.y) for n in manager.graph.nodes()]
    spy = QSignalSpy(view.node_activated)
    child = ids(manager)[1]
    screen_before = card_point(view, child)
    start = empty_spot(view)
    drag(view, start, start + QPoint(-80, -50))
    screen_after = card_point(view, child)
    assert screen_after - screen_before == QPoint(-80, -50)
    assert [(n.id, n.x, n.y) for n in manager.graph.nodes()] == snapshot
    assert spy.count() == 0

def test_pan_stops_after_release(setup):
    manager, view = setup
    child = ids(manager)[1]
    start = empty_spot(view)
    drag(view, start, start + QPoint(-30, 0))
    position = card_point(view, child)
    move(view, start + QPoint(-90, 0), buttons=None)
    assert card_point(view, child) == position

def test_close_button_appears_only_while_hovering(setup):
    manager, view = setup
    child = ids(manager)[1]
    item = view.item_for(child)
    assert not item.close_visible()
    move(view, card_point(view, child), buttons=None)
    assert item.close_visible()
    move(view, empty_spot(view), buttons=None)
    assert not item.close_visible()

def test_clicking_the_x_closes_the_page_without_activating(setup):
    manager, view = setup
    root, child = ids(manager)
    spy = QSignalSpy(view.node_activated)
    move(view, card_point(view, child), buttons=None)
    point = view.close_button_pos(child)
    move(view, point, buttons=None)
    press(view, point)
    release(view, point)
    assert ids(manager) == [root]
    assert spy.count() == 0

def test_press_on_x_and_release_elsewhere_does_not_close(setup):
    manager, view = setup
    root, child = ids(manager)
    move(view, card_point(view, child), buttons=None)
    point = view.close_button_pos(child)
    move(view, point, buttons=None)
    press(view, point)
    move(view, point + QPoint(-100, 0))
    release(view, point + QPoint(-100, 0))
    assert ids(manager) == [root, child]
    item = view.item_for(child)
    assert (item.x(), item.y()) == pos_of(manager, child) == (260.0, 0.0)

def test_closing_the_active_page_with_the_x_picks_a_new_active_one(setup):
    manager, view = setup
    root, child = ids(manager)
    assert manager.graph.active_id == child
    move(view, card_point(view, child), buttons=None)
    point = view.close_button_pos(child)
    move(view, point, buttons=None)
    press(view, point)
    release(view, point)
    assert manager.graph.active_id == root
    assert set(view.node_items()) == {root}
    assert view.edge_count() == 0

def test_closing_the_last_page_with_the_x_leaves_a_blank_one(setup):
    manager, view = setup
    root, child = ids(manager)
    manager.close_page(child)
    view.refresh()
    move(view, card_point(view, root), buttons=None)
    point = view.close_button_pos(root)
    move(view, point, buttons=None)
    press(view, point)
    release(view, point)
    assert len(ids(manager)) == 1
    assert ids(manager) != [root]

def test_node_menu_has_open_and_close(setup):
    manager, view = setup
    root, child = ids(manager)
    menu = view.build_node_menu(root)
    assert [a.text() for a in menu.actions()] == ["Abrir", "Fechar"]
    spy = QSignalSpy(view.node_activated)
    menu.actions()[0].trigger()
    assert spy.count() == 1 and spy.at(0)[0] == root
    menu.actions()[1].trigger()
    assert root not in ids(manager)

def test_background_menu_has_new_page_at_the_clicked_point(setup):
    manager, view = setup
    spot = QPointF(500, -300)
    menu = view.build_background_menu(spot)
    assert [a.text() for a in menu.actions()] == ["Nova página"]
    spy = QSignalSpy(view.new_page_requested)
    menu.actions()[0].trigger()
    assert spy.count() == 1
    assert spy.at(0)[0] == spot

def test_double_click_on_the_background_requests_a_page_there(setup):
    manager, view = setup
    spy = QSignalSpy(view.new_page_requested)
    point = empty_spot(view)
    QTest.mouseDClick(vp(view), LEFT, NO_MOD, point)
    assert spy.count() == 1
    scene = view.mapToScene(point)
    got = spy.at(0)[0]
    assert (got.x(), got.y()) == pytest.approx((scene.x(), scene.y()), abs=1.0)

def test_double_click_on_a_card_does_not_request_a_page(setup):
    manager, view = setup
    child = ids(manager)[1]
    spy = QSignalSpy(view.new_page_requested)
    QTest.mouseDClick(vp(view), LEFT, NO_MOD, card_point(view, child))
    assert spy.count() == 0

def test_page_manager_places_a_page_at_the_given_position(app):
    manager = PageManager()
    try:
        node_id = manager.open_page("about:blank", load=False, position=(321.0, -77.0))
        node = manager.graph.get(node_id)
        assert (node.x, node.y) == (321.0, -77.0)
    finally:
        manager.stack.close()

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    win.activateWindow()
    yield win
    win.close()

def test_new_page_from_the_map_is_created_at_the_point_and_opened(window):
    window.open_map()
    QTest.qWait(50)
    window.map_view.new_page_requested.emit(QPointF(700.0, 400.0))
    assert len(window.manager.graph.nodes()) == 2
    node = window.manager.graph.get(window.manager.graph.active_id)
    assert (node.x, node.y) == (700.0, 400.0)
    assert node.parent_id is None
    assert not window.in_map_mode
    assert window.address.hasFocus()

def test_drag_in_the_map_then_reopen_keeps_the_layout(window):
    window.new_page()
    window.open_map()
    QTest.qWait(100)
    view = window.map_view
    child = window.manager.graph.active_id
    start = card_point(view, child)
    drag(view, start, start + QPoint(0, 120))
    saved = pos_of(window.manager, child)
    assert saved[1] >= 120
    window.close_map()
    window.open_map()
    item = view.item_for(child)
    assert (item.x(), item.y()) == saved

def test_new_child_after_dragging_the_parent_uses_the_new_position(window):
    window.open_map()
    QTest.qWait(100)
    view = window.map_view
    root = window.manager.graph.active_id
    start = card_point(view, root)
    drag(view, start, start + QPoint(0, 200))
    moved = pos_of(window.manager, root)
    assert moved[1] >= 200
    window.close_map()
    child = window.manager.open_page("about:blank", parent_id=root, load=False)
    assert pos_of(window.manager, child) == (moved[0] + map_layout.H, moved[1])

def visible_strip(view):
    bounds = view.content_bounds()
    area = view.mapFromScene(bounds).boundingRect()
    shown = area.intersected(vp(view).rect())
    return shown.width(), shown.height()

def assert_cards_in_view(view):
    bounds = view.content_bounds()
    area = view.mapFromScene(bounds).boundingRect()
    width, height = visible_strip(view)
    assert width >= min(79, area.width() - 1)
    assert height >= min(79, area.height() - 1)

def empty_point(view):
    rect = vp(view).rect()
    for y in range(rect.top() + 3, rect.bottom() - 2, 4):
        for x in range(rect.left() + 3, rect.right() - 2, 4):
            point = QPoint(x, y)
            if view.node_at(point) is None:
                return point
    raise AssertionError("não há ponto vazio para começar o deslocamento")

def pan_hard(view, dx, dy, times=15):
    for _ in range(times):
        start = empty_point(view)
        drag(view, start, start + QPoint(dx, dy), steps=2)

@pytest.mark.parametrize("dx,dy", [(-700, 0), (700, 0), (0, -450), (0, 450), (-700, -450), (700, 450)])
def test_panning_cannot_lose_the_cards(setup, dx, dy):
    manager, view = setup
    pan_hard(view, dx, dy)
    width, height = visible_strip(view)
    assert width >= 79 and height >= 79

def test_panning_limit_also_holds_when_zoomed_in_and_out(setup):
    manager, view = setup
    for steps in (4, -4):
        view.resetTransform()
        view.zoom_by(steps)
        pan_hard(view, -700, -450)
        pan_hard(view, 700, 450, times=40)
        assert_cards_in_view(view)

def test_zooming_in_after_panning_away_does_not_lose_the_cards(setup):
    manager, view = setup
    pan_hard(view, -700, 0)
    view.zoom_by(5, QPoint(50, 50))
    width, height = visible_strip(view)
    assert width >= 79 and height >= 79

def test_panning_back_after_hitting_the_limit_works(setup):
    manager, view = setup
    pan_hard(view, -700, 0)
    child = ids(manager)[1]
    far = card_point(view, child)
    pan_hard(view, 700, 0, times=2)
    assert card_point(view, child).x() > far.x()

def test_closing_cards_pulls_the_view_back_to_the_remaining_ones(setup):
    manager, view = setup
    root, child = ids(manager)
    pan_hard(view, -700, 0)
    manager.close_page(child)
    width, height = visible_strip(view)
    assert width >= 79 and height >= 79

def test_panning_limit_works_with_a_tiny_window(setup):
    manager, view = setup
    view.resize(150, 120)
    QTest.qWait(50)
    pan_hard(view, -100, -80, times=10)
    width, height = visible_strip(view)
    assert width > 0 and height > 0

def test_normal_panning_inside_the_limit_is_not_restricted(setup):
    manager, view = setup
    child = ids(manager)[1]
    before = card_point(view, child)
    start = empty_spot(view)
    drag(view, start, start + QPoint(-60, -40))
    assert card_point(view, child) - before == QPoint(-60, -40)

def test_resetting_the_zoom_after_zooming_out_and_panning_keeps_cards_in_view(setup):
    manager, view = setup
    view.zoom_by(-100)
    pan_hard(view, -700, -450, times=25)
    QTest.keyClick(view, Qt.Key.Key_0)
    assert view.zoom == pytest.approx(1.0)
    width, height = visible_strip(view)
    assert width >= 79 and height >= 79

def test_panning_does_not_move_any_card_in_the_graph(setup):
    manager, view = setup
    snapshot = [(n.id, n.x, n.y) for n in manager.graph.nodes()]
    pan_hard(view, -700, 300)
    assert [(n.id, n.x, n.y) for n in manager.graph.nodes()] == snapshot
