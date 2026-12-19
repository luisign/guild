import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from guild.ui.main_window import MainWindow
from guild.ui.map_view import NodeItem
from guild.ui.window_manager import WindowManager
from tests.helpers import element_center, make_page, run_js, serve_directory, show_and_settle, wait_until

LEFT = Qt.MouseButton.LeftButton
RIGHT = Qt.MouseButton.RightButton
NO_MOD = Qt.KeyboardModifier.NoModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
CTRL = Qt.KeyboardModifier.ControlModifier

BODY = """
<style>a,button{display:block;font-size:28px;margin:26px 20px}</style>
<a id="plain" href="NEXT">plain</a>
<button id="popup" onclick="window.open('NEXT', 'login', 'width=400,height=300')">popup</button>
<button id="tab" onclick="window.open('NEXT')">tab</button>
"""

@pytest.fixture
def windows(app):
    manager = WindowManager()
    yield manager
    for window in manager.windows:
        window.close()
    QTest.qWait(150)

@pytest.fixture
def origin(windows, tmp_path):
    make_page(tmp_path, "b.html", "Pagina B")
    url = make_page(tmp_path, "links.html", "Links", BODY.replace("NEXT", "b.html"))
    window = windows.open_window(url)
    show_and_settle(window)
    assert wait_until(lambda: window.page.title() == "Links")
    QTest.qWait(300)
    return window

def point(window, element_id: str) -> QPoint:
    return element_center(window.page, element_id)

def mouse(window, element_id: str, button=LEFT, modifiers=NO_MOD) -> None:
    target = window.view.focusProxy() or window.view
    QTest.mouseClick(target, button, modifiers, point(window, element_id))

def newest(windows, *known):
    fresh = [w for w in windows.windows if w not in known]
    assert len(fresh) == 1
    return fresh[0]

def action_named(menu, text: str):
    return next(a for a in menu.actions() if a.text().split("\t")[0] == text)

def test_open_window_registers_and_shows_a_window_with_a_blank_page(windows):
    window = windows.open_window()
    assert windows.windows == [window]
    assert window.isVisible()
    assert len(window.manager.graph) == 1
    assert wait_until(lambda: window.address.hasFocus())

def test_start_url_is_loaded_in_the_first_page(windows, tmp_path):
    window = windows.open_window(make_page(tmp_path, "a.html", "Pagina A"))
    assert wait_until(lambda: window.page.title() == "Pagina A")

def test_ctrl_n_opens_a_new_window(windows, origin):
    origin.shortcuts["Ctrl+N"].activated.emit()
    assert len(windows.windows) == 2
    assert newest(windows, origin) is not origin

def test_ctrl_n_key_press_opens_a_new_window(windows, origin):
    origin.activateWindow()
    origin.view.setFocus()
    QTest.keyClick(origin.view, Qt.Key.Key_N, CTRL)
    assert wait_until(lambda: len(windows.windows) == 2)

def test_ctrl_n_works_in_map_mode(windows, origin):
    origin.open_map()
    origin.shortcuts["Ctrl+N"].activated.emit()
    assert len(windows.windows) == 2
    assert origin.in_map_mode

def test_menu_has_new_window_and_it_works(windows, origin):
    actions = origin.menu_button.menu().actions()
    entry = action_named(origin.menu_button.menu(), "Nova janela")
    assert entry.text() == "Nova janela\tCtrl+N"
    assert entry.isEnabled()
    assert [a.text() for a in actions if not a.isSeparator()].index("Nova janela\tCtrl+N") < [
        a.text() for a in actions if not a.isSeparator()
    ].index("Nova janela privada\tCtrl+Shift+N")
    entry.trigger()
    assert len(windows.windows) == 2

def test_a_new_window_starts_with_its_own_empty_map(windows, origin):
    origin.open_new_window()
    other = newest(windows, origin)
    assert other.manager is not origin.manager
    assert other.manager.graph is not origin.manager.graph
    assert other.map_view is not origin.map_view
    assert len(other.manager.graph) == 1
    assert other.manager.graph.active.parent_id is None
    other.open_map()
    cards = [i for i in other.map_view.scene().items() if isinstance(i, NodeItem)]
    assert len(cards) == 1

def test_maps_of_different_windows_are_independent(windows, origin):
    origin.open_new_window()
    other = newest(windows, origin)
    other.new_page()
    other.new_page()
    origin.new_page()
    assert len(other.manager.graph) == 3
    assert len(origin.manager.graph) == 2
    first = origin.manager.graph.nodes()[0].id
    origin.manager.close_page(first)
    assert len(origin.manager.graph) == 1
    assert len(other.manager.graph) == 3
    assert other.manager.graph.active_id in other.manager.graph

def test_pages_share_the_profile_between_windows(windows, origin):
    origin.open_new_window()
    other = newest(windows, origin)
    assert other.page.profile() is origin.page.profile()

def test_a_new_window_has_the_same_size_as_the_source(windows, origin):
    origin.resize(900, 650)
    QTest.qWait(100)
    origin.open_new_window()
    other = newest(windows, origin)
    QTest.qWait(100)
    assert other.size() == origin.size()

def test_shift_click_opens_the_link_in_a_new_window(windows, origin):
    mouse(origin, "plain", LEFT, SHIFT)
    assert wait_until(lambda: len(windows.windows) == 2)
    other = newest(windows, origin)
    assert wait_until(lambda: other.page.title() == "Pagina B")
    assert len(other.manager.graph) == 1
    assert other.manager.graph.active.parent_id is None
    assert other.manager.graph.active.url.endswith("b.html")
    assert len(origin.manager.graph) == 1
    assert origin.page.title() == "Links"

def test_shift_click_does_not_focus_the_address_bar_of_the_new_window(windows, origin):
    mouse(origin, "plain", LEFT, SHIFT)
    assert wait_until(lambda: len(windows.windows) == 2)
    other = newest(windows, origin)
    assert wait_until(lambda: other.page.title() == "Pagina B")
    QTest.qWait(200)
    assert not other.address.hasFocus()
    assert other.address.text().endswith("b.html")

def test_context_menu_has_open_in_new_window_after_new_page(windows, origin):
    origin.view.last_menu = None
    mouse(origin, "plain", RIGHT)
    assert wait_until(lambda: origin.view.last_menu is not None)
    menu = origin.view.last_menu
    texts = [a.text() for a in menu.actions() if a.text()]
    assert texts[:3] == ["Abrir link em nova página", "Abrir link em nova janela", "Copiar endereço do link"]
    menu.close()

def test_context_menu_opens_the_link_in_a_new_window(windows, origin):
    origin.view.last_menu = None
    mouse(origin, "plain", RIGHT)
    assert wait_until(lambda: origin.view.last_menu is not None)
    menu = origin.view.last_menu
    action_named(menu, "Abrir link em nova janela").trigger()
    menu.close()
    assert wait_until(lambda: len(windows.windows) == 2)
    other = newest(windows, origin)
    assert wait_until(lambda: other.page.title() == "Pagina B")
    assert len(origin.manager.graph) == 1 and origin.page.title() == "Links"
    assert len(other.manager.graph) == 1

def test_links_that_open_pages_still_create_nodes_not_windows(windows, origin):
    mouse(origin, "tab")
    assert wait_until(lambda: len(origin.manager.graph) == 2)
    QTest.qWait(300)
    assert len(windows.windows) == 1

def test_login_style_popups_stay_as_nodes(windows, origin):
    mouse(origin, "popup")
    assert wait_until(lambda: len(origin.manager.graph) == 2)
    assert wait_until(lambda: origin.page.title() == "Pagina B")
    QTest.qWait(300)
    assert len(windows.windows) == 1

def test_automatic_window_requests_are_blocked(windows, tmp_path):
    make_page(tmp_path, "b.html", "Pagina B")
    url = make_page(tmp_path, "auto.html", "Auto", "<script>window.open('b.html', '_blank', 'popup')</script>")
    window = windows.open_window(url)
    blocked = []
    window.page.new_window_blocked.connect(blocked.append)
    window.navigate(url)
    assert wait_until(lambda: len(blocked) >= 1)
    QTest.qWait(300)
    assert len(windows.windows) == 1 and len(window.manager.graph) == 1

def test_closing_a_window_leaves_the_others_and_unregisters_it(windows, origin):
    origin.open_new_window()
    other = newest(windows, origin)
    other.close()
    assert wait_until(lambda: len(windows.windows) == 1)
    assert windows.windows == [origin]
    assert origin.isVisible()
    assert origin.page.title() == "Links"

def test_closing_the_source_window_does_not_close_the_one_it_opened(windows, origin):
    mouse(origin, "plain", LEFT, SHIFT)
    assert wait_until(lambda: len(windows.windows) == 2)
    other = newest(windows, origin)
    assert wait_until(lambda: other.page.title() == "Pagina B")
    origin.close()
    assert wait_until(lambda: windows.windows == [other])
    assert other.isVisible()
    assert other.page.title() == "Pagina B"

def test_many_windows_can_be_opened_and_closed(windows, origin):
    for _ in range(5):
        origin.open_new_window()
    assert len(windows.windows) == 6
    for window in windows.windows[1:]:
        window.close()
    assert wait_until(lambda: windows.windows == [origin])
    origin.open_new_window()
    assert len(windows.windows) == 2

def test_a_bare_window_without_manager_just_emits_the_request(app):
    window = MainWindow()
    requests = []
    window.new_window_requested.connect(requests.append)
    window.open_new_window()
    assert requests == [None]
    window.close()

def test_shift_click_window_keeps_working_with_a_served_page(windows, tmp_path):
    make_page(tmp_path, "b.html", "Pagina B")
    make_page(tmp_path, "links.html", "Links", BODY.replace("NEXT", "b.html"))
    server, port = serve_directory(tmp_path)
    try:
        window = windows.open_window(f"http://127.0.0.1:{port}/links.html")
        assert wait_until(lambda: window.page.title() == "Links")
        QTest.qWait(300)
        mouse(window, "plain", LEFT, SHIFT)
        assert wait_until(lambda: len(windows.windows) == 2)
        other = newest(windows, window)
        assert wait_until(lambda: other.page.title() == "Pagina B")
        assert run_js(other.page, "document.title") == "Pagina B"
    finally:
        server.shutdown()
