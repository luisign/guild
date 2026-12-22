import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from guild import i18n
from guild.ui.main_window import MainWindow
from tests.helpers import click, element_center, make_page, run_js, show_and_settle, wait_until

CTRL = Qt.KeyboardModifier.ControlModifier
NONE = Qt.KeyboardModifier.NoModifier
BUTTON = (
    "<button id='go' style='width:200px;height:60px' onclick='document.documentElement.requestFullscreen()'>go</button>"
    "<button id='leave' style='width:200px;height:60px' onclick='document.exitFullscreen()'>leave</button>"
    "<script>window.log=[];document.addEventListener('keydown',e=>log.push(e.key));</script>"
)

class FakeRequest:
    def __init__(self, on):
        self._on = on
        self.result = None

    def toggleOn(self):
        return self._on

    def accept(self):
        self.result = "accepted"

    def reject(self):
        self.result = "rejected"

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    win.activateWindow()
    yield win
    win.close()

def press(window, key, modifiers=NONE):
    QTest.keyClick(window.view.focusProxy() or window.view, key, modifiers)
    QTest.qWait(60)

def load_button_page(window, tmp_path, name="fs.html"):
    window.navigate(make_page(tmp_path, name, "Fullscreen", BUTTON))
    assert wait_until(lambda: window.page.title() == "Fullscreen")
    window.view.setFocus()

def page_is_fullscreen(window):
    return run_js(window.page, "String(!!document.fullscreenElement)") == "true"

def enter_from_site(window):
    click(window.view, element_center(window.page, "go"))
    assert wait_until(lambda: window.isFullScreen())
    assert wait_until(lambda: page_is_fullscreen(window))

def leave_from_site(window):
    run_js(window.page, "document.exitFullscreen(); 0")

def wait_windowed(window):
    assert wait_until(lambda: not window.isFullScreen())

def wait_page_left(window):
    assert wait_until(lambda: not page_is_fullscreen(window))

def test_f11_enters_full_screen_and_hides_the_whole_bar(window):
    assert window.top_bar.isVisible()
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    assert wait_until(lambda: not window.top_bar.isVisible())
    assert not window.address_field.isVisible()
    assert not window.menu_button.isVisible()
    assert not window.chrome.controls.isVisible()
    assert window.content.geometry().top() == 0
    assert window.content.geometry().width() == window.width()

def test_f11_again_leaves_full_screen_and_brings_the_bar_back(window):
    top = window.content.geometry().top()
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    press(window, Qt.Key.Key_F11)
    wait_windowed(window)
    assert wait_until(lambda: window.top_bar.isVisible())
    assert window.content.geometry().top() == top
    assert window.chrome.controls.isVisible()

def test_esc_leaves_full_screen_when_the_page_has_the_focus(window):
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    assert window.view.focusProxy().hasFocus()
    press(window, Qt.Key.Key_Escape)
    wait_windowed(window)
    assert window.top_bar.isVisible()

def test_esc_is_kept_from_the_page_only_while_in_full_screen(window, tmp_path):
    load_button_page(window, tmp_path)
    press(window, Qt.Key.Key_Escape)
    assert run_js(window.page, "JSON.stringify(log)") == '["Escape"]'
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    press(window, Qt.Key.Key_Escape)
    wait_windowed(window)
    assert run_js(window.page, "JSON.stringify(log)") == '["Escape"]'

def test_esc_does_nothing_in_a_normal_window(window):
    assert not window.fullscreen_escape.isEnabled()
    press(window, Qt.Key.Key_Escape)
    assert not window.isFullScreen()
    assert window.top_bar.isVisible()

def test_the_esc_shortcut_is_only_on_while_in_full_screen(window):
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.fullscreen_escape.isEnabled())
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: not window.fullscreen_escape.isEnabled())

def test_a_maximized_window_comes_back_maximized(window):
    window.showMaximized()
    assert wait_until(lambda: window.isMaximized())
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    press(window, Qt.Key.Key_Escape)
    wait_windowed(window)
    assert wait_until(lambda: window.isMaximized())
    window.showNormal()

def test_a_normal_window_comes_back_normal(window):
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    press(window, Qt.Key.Key_Escape)
    wait_windowed(window)
    assert not window.isMaximized()

def test_the_menu_entry_enters_full_screen(window):
    entry = next(a for a in window.menu_button.menu().actions() if a.text() == "Tela cheia\tF11")
    assert entry.isEnabled()
    entry.trigger()
    assert wait_until(lambda: window.isFullScreen())
    assert not window.top_bar.isVisible()

def test_the_menu_entry_is_also_there_in_private_windows(app):
    win = MainWindow(private=True)
    show_and_settle(win)
    entry = next(a for a in win.menu_button.menu().actions() if a.text() == "Tela cheia\tF11")
    assert entry.isEnabled()
    win.close()

def test_the_zoom_works_in_full_screen(window):
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    press(window, Qt.Key.Key_Equal, CTRL)
    assert window.page.zoom_percent == 110
    press(window, Qt.Key.Key_0, CTRL)
    assert window.page.zoom_percent == 100

def test_a_site_can_ask_for_full_screen_and_the_window_follows(window, tmp_path):
    load_button_page(window, tmp_path)
    assert not window.isFullScreen()
    enter_from_site(window)
    assert wait_until(lambda: not window.top_bar.isVisible())
    assert window.content.geometry().top() == 0

def test_esc_leaves_the_full_screen_a_site_asked_for(window, tmp_path):
    load_button_page(window, tmp_path)
    enter_from_site(window)
    press(window, Qt.Key.Key_Escape)
    wait_windowed(window)
    wait_page_left(window)
    assert window.top_bar.isVisible()
    assert run_js(window.page, "JSON.stringify(log)") == "[]"

def test_the_site_can_leave_full_screen_by_itself(window, tmp_path):
    load_button_page(window, tmp_path)
    enter_from_site(window)
    leave_from_site(window)
    wait_windowed(window)
    assert wait_until(lambda: window.top_bar.isVisible())
    assert window._site_fullscreen_node is None

def test_a_site_leaving_keeps_the_window_full_screen_if_f11_was_used_first(window, tmp_path):
    load_button_page(window, tmp_path)
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    enter_from_site(window)
    leave_from_site(window)
    wait_page_left(window)
    QTest.qWait(200)
    assert window.isFullScreen()
    assert not window.top_bar.isVisible()
    press(window, Qt.Key.Key_Escape)
    wait_windowed(window)

def test_esc_goes_back_one_level_at_a_time_when_both_modes_are_on(window, tmp_path):
    load_button_page(window, tmp_path)
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    enter_from_site(window)
    press(window, Qt.Key.Key_Escape)
    wait_page_left(window)
    QTest.qWait(200)
    assert window.isFullScreen()
    assert window._site_fullscreen_node is None
    press(window, Qt.Key.Key_Escape)
    wait_windowed(window)

def test_f11_leaves_both_modes_at_once(window, tmp_path):
    load_button_page(window, tmp_path)
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    enter_from_site(window)
    press(window, Qt.Key.Key_F11)
    wait_windowed(window)
    wait_page_left(window)
    assert window._site_fullscreen_node is None
    assert window.top_bar.isVisible()

def test_f11_during_a_site_full_screen_leaves_it(window, tmp_path):
    load_button_page(window, tmp_path)
    enter_from_site(window)
    press(window, Qt.Key.Key_F11)
    wait_windowed(window)
    wait_page_left(window)

def test_a_site_can_enter_full_screen_again_after_leaving(window, tmp_path):
    load_button_page(window, tmp_path)
    for _ in range(2):
        enter_from_site(window)
        press(window, Qt.Key.Key_Escape)
        wait_windowed(window)
        wait_page_left(window)

def test_navigating_away_from_a_full_screen_site_leaves_it(window, tmp_path):
    load_button_page(window, tmp_path)
    enter_from_site(window)
    window.navigate(make_page(tmp_path, "other.html", "Other"))
    wait_windowed(window)
    assert wait_until(lambda: window.page.title() == "Other")
    assert window.top_bar.isVisible()

def test_closing_the_page_that_is_full_screen_gives_the_window_back(window, tmp_path):
    load_button_page(window, tmp_path)
    window.new_page()
    window.manager.activate(window.manager.graph.nodes()[0].id)
    window.view.setFocus()
    enter_from_site(window)
    window.close_current_page()
    wait_windowed(window)
    assert window._site_fullscreen_node is None
    assert window.top_bar.isVisible()

def test_switching_pages_leaves_the_full_screen_of_the_site(window, tmp_path):
    load_button_page(window, tmp_path)
    first = window.manager.current_id
    window.manager.open_page("about:blank", activate=False)
    enter_from_site(window)
    window.shortcuts["Ctrl+Tab"].activated.emit()
    assert window.manager.current_id != first
    wait_windowed(window)
    assert window._site_fullscreen_node is None
    window.manager.activate(first)
    wait_page_left(window)

def test_a_request_from_a_page_in_the_background_is_refused(window, tmp_path):
    load_button_page(window, tmp_path)
    background = window.manager.open_page("about:blank", activate=False)
    request = FakeRequest(True)
    window._on_fullscreen_requested(background, request)
    assert request.result == "rejected"
    assert not window.isFullScreen()
    assert window._site_fullscreen_node is None

def test_a_request_is_refused_in_map_mode(window):
    window.open_map()
    request = FakeRequest(True)
    window._on_fullscreen_requested(window.manager.current_id, request)
    assert request.result == "rejected"
    assert not window.isFullScreen()
    window.close_map()

def test_a_request_from_the_active_page_is_accepted(window):
    request = FakeRequest(True)
    window._on_fullscreen_requested(window.manager.current_id, request)
    assert request.result == "accepted"
    assert wait_until(lambda: window.isFullScreen())
    leave = FakeRequest(False)
    window._on_fullscreen_requested(window.manager.current_id, leave)
    assert leave.result == "accepted"
    wait_windowed(window)

def test_a_second_request_during_a_site_full_screen_does_not_pin_the_window(window):
    node = window.manager.current_id
    window._on_fullscreen_requested(node, FakeRequest(True))
    assert wait_until(lambda: window.isFullScreen())
    window._on_fullscreen_requested(node, FakeRequest(True))
    window._on_fullscreen_requested(node, FakeRequest(False))
    wait_windowed(window)
    assert window._site_fullscreen_node is None

def test_entering_full_screen_moves_the_focus_to_the_page(window):
    window.address.setFocus()
    assert window.address.hasFocus()
    window.toggle_fullscreen()
    assert wait_until(lambda: window.isFullScreen())
    assert window.view.focusProxy().hasFocus()
    press(window, Qt.Key.Key_Escape)
    wait_windowed(window)

def test_a_request_to_leave_is_always_accepted(window):
    request = FakeRequest(False)
    window._on_fullscreen_requested(window.manager.current_id, request)
    assert request.result == "accepted"
    assert not window.isFullScreen()

def test_the_engine_has_full_screen_support_turned_on_for_every_page(window):
    from PySide6.QtWebEngineCore import QWebEngineSettings

    window.new_page()
    for node in window.manager.graph.nodes():
        settings = window.manager.page_of(node.id).settings()
        assert settings.testAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled)

def test_esc_closes_the_find_bar_before_leaving_full_screen(window, tmp_path):
    load_button_page(window, tmp_path)
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    window.open_find_bar()
    assert window.find_bar.isVisible()
    QTest.keyClick(window.find_bar.field, Qt.Key.Key_Escape)
    assert not window.find_bar.isVisible()
    assert window.isFullScreen()
    press(window, Qt.Key.Key_Escape)
    wait_windowed(window)

def test_esc_closes_a_panel_before_leaving_full_screen(window):
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    window.open_history()
    assert wait_until(lambda: window.history_panel.isVisible())
    QTest.keyClick(window.history_panel.search, Qt.Key.Key_Escape)
    assert wait_until(lambda: not window.history_panel.isVisible())
    assert window.isFullScreen()
    press(window, Qt.Key.Key_Escape)
    wait_windowed(window)

def test_esc_closes_the_map_before_leaving_full_screen(window):
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    window.open_map()
    assert window.in_map_mode
    QTest.keyClick(window.map_view, Qt.Key.Key_Escape)
    assert not window.in_map_mode
    assert window.isFullScreen()
    press(window, Qt.Key.Key_Escape)
    wait_windowed(window)

def test_esc_on_the_window_itself_also_leaves_full_screen(window):
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    window.setFocus()
    QTest.keyClick(window, Qt.Key.Key_Escape)
    wait_windowed(window)

def test_opening_the_map_ends_a_site_full_screen(window, tmp_path):
    load_button_page(window, tmp_path)
    enter_from_site(window)
    window.open_map()
    wait_windowed(window)
    assert window.in_map_mode
    assert window._site_fullscreen_node is None
    window.close_map()
    wait_page_left(window)

def test_the_map_opens_inside_a_full_screen_started_with_f11(window):
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    window.open_map()
    assert window.in_map_mode
    assert window.isFullScreen()
    assert not window.top_bar.isVisible()
    window.close_map()
    press(window, Qt.Key.Key_Escape)
    wait_windowed(window)

def test_ctrl_l_leaves_full_screen_so_the_address_bar_can_be_seen(window):
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    window.shortcuts["Ctrl+L"].activated.emit()
    wait_windowed(window)
    assert window.top_bar.isVisible()
    assert wait_until(lambda: window.address.hasFocus())

def test_a_new_page_leaves_full_screen_too(window, tmp_path):
    load_button_page(window, tmp_path)
    enter_from_site(window)
    window.shortcuts["Ctrl+T"].activated.emit()
    wait_windowed(window)
    assert window.top_bar.isVisible()
    assert wait_until(lambda: window.address.hasFocus())

def test_the_find_bar_and_toast_sit_inside_the_window_in_full_screen(window):
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    window.open_find_bar()
    QTest.qWait(100)
    bar = window.find_bar.geometry()
    body = window._body.rect()
    assert body.contains(bar.topLeft()) and body.contains(bar.bottomRight())
    assert bar.top() < 40

def test_the_permission_popover_does_not_depend_on_the_hidden_bar(window):
    window.permission_popover.show_request("example.com", "usar o microfone", 0)
    window.permission_popover.show()
    window._place_permission_popover()
    normal_left = window.permission_popover.x()
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    QTest.qWait(100)
    pad = window.permission_popover._pad
    popover = window.permission_popover.geometry().adjusted(pad, pad, -pad, -pad)
    body = window._body.rect()
    assert body.contains(popover.topLeft())
    assert popover.right() <= body.right()
    assert window.permission_popover.x() < normal_left
    assert popover.top() <= 20
    window.permission_popover.hide()

def test_the_page_fills_the_whole_screen_with_square_corners(window):
    press(window, Qt.Key.Key_F11)
    assert wait_until(lambda: window.isFullScreen())
    QTest.qWait(100)
    view = window.view
    assert view.mapTo(window, QPoint(0, 0)) == QPoint(0, 0)
    assert view.width() == window.width() and view.height() == window.height()
    assert window.chrome.current_radius() == 0

@pytest.mark.parametrize(
    ("code", "text"),
    [("pt-BR", "Tela cheia\tF11"), ("en", "Full screen\tF11"), ("es", "Pantalla completa\tF11")],
)
def test_the_menu_entry_follows_the_language(app, code, text):
    i18n.set_language(code)
    win = MainWindow()
    show_and_settle(win)
    assert text in [a.text() for a in win.menu_button.menu().actions()]
    win.close()
