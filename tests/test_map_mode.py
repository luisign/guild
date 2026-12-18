import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from guild.ui.main_window import MainWindow
from tests.helpers import make_page, run_js, show_and_settle, wait_until

CTRL = Qt.KeyboardModifier.ControlModifier

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    win.activateWindow()
    yield win
    win.close()

def load(window, tmp_path, name, title, body=""):
    window.navigate(make_page(tmp_path, name, title, body))
    assert wait_until(lambda: window.page.title() == title)

def center_of(window, node_id):
    return window.map_view.mapFromScene(window.map_view.item_for(node_id).pos())

def click_node(window, node_id):
    QTest.mouseClick(
        window.map_view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center_of(window, node_id)
    )

def test_starts_in_navigation_mode(window):
    assert not window.in_map_mode
    assert window.content.currentWidget() is window.manager.stack
    assert not window.map_button.isChecked()

def test_ctrl_m_opens_and_closes_the_map_from_the_page(window):
    window.view.setFocus()
    QTest.keyClick(window.view, Qt.Key.Key_M, CTRL)
    assert wait_until(lambda: window.in_map_mode)
    assert window.map_button.isChecked()
    assert not window.manager.stack.isVisible()
    QTest.keyClick(window.map_view, Qt.Key.Key_M, CTRL)
    assert wait_until(lambda: not window.in_map_mode)
    assert not window.map_button.isChecked()
    assert window.manager.stack.isVisible()

def test_map_button_toggles_the_map(window):
    window.map_button.click()
    assert window.in_map_mode and window.map_button.isChecked()
    window.map_button.click()
    assert not window.in_map_mode and not window.map_button.isChecked()

def test_escape_returns_to_the_active_page(window):
    window.open_map()
    QTest.keyClick(window.map_view, Qt.Key.Key_Escape)
    assert not window.in_map_mode

def test_returning_from_the_map_shows_the_same_active_page(window, tmp_path):
    load(window, tmp_path, "a.html", "Pagina A")
    first = window.manager.current_id
    window.new_page()
    load(window, tmp_path, "b.html", "Pagina B")
    window.manager.activate(first)
    window.open_map()
    window.close_map()
    assert window.manager.current_id == first
    assert window.page.title() == "Pagina A"
    assert window.windowTitle().startswith("Pagina A")

def test_page_state_survives_a_trip_to_the_map(window, tmp_path):
    body = "<div style='height:4000px'>x</div><input id='campo'>"
    load(window, tmp_path, "a.html", "Pagina A", body)
    run_js(window.page, "window.scrollTo(0, 1200); window.marcador = 'vivo'; document.getElementById('campo').value='texto'; 0")
    history_before = window.page.history().count()
    window.open_map()
    QTest.qWait(300)
    window.close_map()
    assert run_js(window.page, "window.marcador") == "vivo"
    assert run_js(window.page, "window.scrollY") == 1200
    assert run_js(window.page, "document.getElementById('campo').value") == "texto"
    assert window.page.history().count() == history_before

def test_navigation_controls_are_disabled_in_map_mode_and_restored_after(window, tmp_path):
    load(window, tmp_path, "a.html", "Pagina A")
    load(window, tmp_path, "b.html", "Pagina B")
    assert wait_until(lambda: window.back_button.isEnabled())
    window.open_map()
    assert not window.back_button.isEnabled()
    assert not window.forward_button.isEnabled()
    assert not window.reload_button.isEnabled()
    assert window.back_button.isVisible() and window.reload_button.isVisible()
    window.close_map()
    assert window.back_button.isEnabled()
    assert window.reload_button.isEnabled()

def test_navigation_shortcuts_work_on_the_page_but_do_nothing_in_map_mode(window, tmp_path):
    load(window, tmp_path, "a.html", "Pagina A")
    load(window, tmp_path, "b.html", "Pagina B")
    starts = []
    window.page.loadStarted.connect(lambda: starts.append(1))
    window.open_map()
    for sequence in ("Alt+Left", "Alt+Right", "F5", "Ctrl+R"):
        window.shortcuts[sequence].activated.emit()
    QTest.qWait(600)
    assert starts == []
    assert window.page.title() == "Pagina B"
    window.close_map()
    window.shortcuts["Alt+Left"].activated.emit()
    assert wait_until(lambda: window.page.title() == "Pagina A")

def test_find_is_unavailable_in_map_mode_and_opening_the_map_closes_it(window, tmp_path):
    load(window, tmp_path, "t.html", "Texto", "<p>casa casa</p>")
    window.open_find_bar()
    assert window.find_bar.isVisible()
    window.open_map()
    assert not window.find_bar.isVisible()
    window.open_find_bar()
    assert not window.find_bar.isVisible()
    QTest.keyClick(window.map_view, Qt.Key.Key_F, CTRL)
    assert not window.find_bar.isVisible()

def test_ctrl_l_leaves_the_map_and_focuses_the_address_bar(window):
    window.open_map()
    QTest.keyClick(window.map_view, Qt.Key.Key_L, CTRL)
    assert wait_until(lambda: not window.in_map_mode)
    assert window.address.hasFocus() or not window.isActiveWindow()

def test_focusing_the_address_field_leaves_the_map(window):
    window.open_map()
    window.address.setFocus(Qt.FocusReason.MouseFocusReason)
    if window.isActiveWindow():
        assert wait_until(lambda: not window.in_map_mode)
        assert window.address.hasFocus()

def test_ctrl_t_in_the_map_creates_a_page_and_goes_to_it(window):
    first = window.manager.current_id
    window.open_map()
    QTest.keyClick(window.map_view, Qt.Key.Key_T, CTRL)
    assert wait_until(lambda: len(window.manager.graph) == 2)
    assert not window.in_map_mode
    assert window.manager.current_id != first
    assert window.manager.graph.active.parent_id is None

def test_clicking_a_node_activates_its_page_and_leaves_the_map(window, tmp_path):
    load(window, tmp_path, "a.html", "Pagina A")
    first = window.manager.current_id
    window.new_page()
    load(window, tmp_path, "b.html", "Pagina B")
    second = window.manager.current_id
    window.open_map()
    assert window.map_view.item_for(second).active
    click_node(window, first)
    assert window.manager.current_id == first
    assert not window.in_map_mode
    assert window.windowTitle().startswith("Pagina A")

def test_clicking_the_already_active_node_just_returns_to_the_page(window):
    window.open_map()
    click_node(window, window.manager.current_id)
    assert not window.in_map_mode and len(window.manager.graph) == 1

def test_map_marks_the_active_page_correctly(window):
    first = window.manager.current_id
    second = window.manager.open_page("about:blank", parent_id=first, load=False)
    third = window.manager.open_page("about:blank", parent_id=first, load=False)
    window.open_map()
    for node_id in (first, second, third):
        window.manager.activate(node_id)
        flags = {i: item.active for i, item in window.map_view.node_items().items()}
        assert flags == {i: i == node_id for i in (first, second, third)}

def test_ctrl_tab_in_the_map_moves_the_highlight_and_stays_in_the_map(window):
    first = window.manager.current_id
    second = window.manager.open_page("about:blank", parent_id=first, load=False)
    window.open_map()
    assert window.map_view.item_for(second).active
    QTest.keyClick(window.map_view, Qt.Key.Key_Tab, CTRL)
    assert wait_until(lambda: window.map_view.item_for(first).active)
    assert window.in_map_mode

def test_ctrl_w_in_the_map_closes_the_page_and_updates_the_map(window):
    first = window.manager.current_id
    second = window.manager.open_page("about:blank", parent_id=first, load=False)
    window.open_map()
    QTest.keyClick(window.map_view, Qt.Key.Key_W, CTRL)
    assert wait_until(lambda: second not in window.map_view.node_items())
    assert window.in_map_mode
    assert window.map_view.item_for(first).active

def test_background_page_title_appears_on_the_open_map(window, tmp_path):
    window.open_map()
    origin = window.manager.current_id
    child = window.manager.open_page(make_page(tmp_path, "b.html", "Pagina B"), parent_id=origin, activate=False)
    assert wait_until(lambda: window.map_view.item_for(child) is not None)
    assert wait_until(lambda: window.map_view.item_for(child).title == "Pagina B")
    assert window.in_map_mode

def test_opening_the_map_centers_the_active_page(window):
    first = window.manager.current_id
    window.manager.open_page("about:blank", parent_id=first, load=False)
    deep = window.manager.open_page("about:blank", parent_id=first, load=False)
    window.manager.graph.move(deep, 2400.0, -1700.0)
    window.open_map()
    centre = window.map_view.viewport().rect().center()
    point = center_of(window, deep)
    assert abs(point.x() - centre.x()) <= 2 and abs(point.y() - centre.y()) <= 2

def test_background_pages_show_up_connected_to_their_origin(window):
    origin = window.manager.current_id
    child = window.manager.open_page("about:blank", parent_id=origin, activate=False, load=False)
    window.open_map()
    assert set(window.map_view.node_items()) == {origin, child}
    assert window.map_view.edge_count() == 1
    assert window.map_view.item_for(origin).active
