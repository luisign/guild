import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtTest import QSignalSpy, QTest

from guild import i18n
from guild.core.page_manager import PageManager
from guild.core.session import SessionPage, SessionSnapshot
from guild.i18n import CATALOGS, tr
from guild.ui.browser_profile import create_private_profile
from guild.ui.devtools_panel import DEFAULT_WIDTH, MIN_WIDTH, DevToolsPage
from guild.ui.main_window import DEVTOOLS_MIN_PAGE_WIDTH, MainWindow
from tests.helpers import make_page, show_and_settle, wait_until

class FakeRequest:
    def __init__(self, on):
        self._on = on

    def toggleOn(self):
        return self._on

    def accept(self):
        pass

    def reject(self):
        pass

class FakeContextRequest:
    def linkUrl(self):
        return QUrl()

    def mediaType(self):
        return 0

    def mediaUrl(self):
        return QUrl()

    def isContentEditable(self):
        return False

    def selectedText(self):
        return ""

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    win.activateWindow()
    yield win
    win.close()
    QTest.qWait(100)

@pytest.fixture
def pages(tmp_path):
    return {name: make_page(tmp_path, f"{name}.html", f"Pagina {name.upper()}") for name in "abc"}

def shortcut(window, sequence):
    window.shortcuts[sequence].activated.emit()

def panel_origin(window):
    return window.devtools_panel.mapTo(window._body, QPoint(0, 0))

def second_node(window, pages, activate=True):
    return window.manager.open_page(pages["b"], activate=activate)

def test_the_panel_starts_hidden_and_nothing_is_attached(window):
    assert not window.devtools_open
    assert not window.devtools_panel.attached
    assert window.page.devToolsPage() is None

@pytest.mark.parametrize("sequence", ["F12", "Ctrl+Shift+I"])
def test_the_shortcuts_open_and_close_the_developer_tools(window, sequence):
    shortcut(window, sequence)
    assert window.devtools_open
    assert window.devtools_panel.attached
    assert isinstance(window.page.devToolsPage(), DevToolsPage)
    shortcut(window, sequence)
    assert not window.devtools_open
    assert not window.devtools_panel.attached
    assert window.page.devToolsPage() is None

def test_both_shortcuts_toggle_the_same_panel(window):
    shortcut(window, "F12")
    shortcut(window, "Ctrl+Shift+I")
    assert not window.devtools_open
    shortcut(window, "Ctrl+Shift+I")
    shortcut(window, "F12")
    assert not window.devtools_open

def test_the_keyboard_opens_it_from_the_page(window):
    window.view.setFocus()
    QTest.keyClick(window.view.focusProxy() or window.view, Qt.Key.Key_F12)
    assert wait_until(lambda: window.devtools_open, 3000)

def test_it_opens_inside_the_same_window_on_the_right_side(window):
    window.open_devtools()
    panel = window.devtools_panel
    assert panel.window() is window
    assert panel.parentWidget() is window._body
    content = window.content.geometry()
    assert panel_origin(window).x() > content.right()
    assert panel_origin(window).y() == content.top()
    assert panel.height() == window.content.height()
    assert panel.handle.geometry().left() == 0
    assert panel_origin(window).x() + panel.width() == window._body.width()

def test_it_opens_with_the_default_width_and_the_page_gives_way(window):
    before = window.content.width()
    window.open_devtools()
    QTest.qWait(50)
    assert window.devtools_panel.width() == DEFAULT_WIDTH
    assert window.content.width() == before - DEFAULT_WIDTH
    window.close_devtools()
    QTest.qWait(50)
    assert window.content.width() == before

def test_it_does_not_open_a_separate_window(window, app):
    before = {w for w in app.topLevelWidgets() if w.isVisible()}
    window.open_devtools()
    QTest.qWait(200)
    assert {w for w in app.topLevelWidgets() if w.isVisible()} == before

def test_the_close_button_in_the_header_closes_it(window):
    window.open_devtools()
    window.devtools_panel.close_button.click()
    assert not window.devtools_open
    assert not window.devtools_panel.attached
    assert window.page.devToolsPage() is None

def test_opening_again_starts_a_fresh_view(window):
    window.open_devtools()
    first = window.devtools_panel.view
    window.close_devtools()
    window.open_devtools()
    assert window.devtools_panel.view is not first
    assert window.devtools_open

def test_opening_twice_keeps_the_same_view(window):
    window.open_devtools()
    view = window.devtools_panel.view
    assert window.open_devtools() is True
    assert window.devtools_panel.view is view

def test_closing_when_closed_is_harmless(window):
    window.close_devtools()
    assert not window.devtools_open

def test_the_view_loads_the_developer_tools(window):
    window.open_devtools()
    assert wait_until(lambda: window.devtools_panel.view.url().scheme() == "devtools", 20000)

def test_the_menu_has_the_entry_with_its_shortcut(window):
    texts = [action.text() for action in window.menu_button.menu().actions() if not action.isSeparator()]
    assert f"{tr('menu.devtools')}\tF12" in texts
    assert texts.index(f"{tr('menu.devtools')}\tF12") == texts.index(f"{tr('menu.print')}\tCtrl+P") + 1

def test_the_menu_entry_toggles_it(window):
    window.devtools_action.trigger()
    assert wait_until(lambda: window.devtools_open, 3000)
    window.devtools_action.trigger()
    assert wait_until(lambda: not window.devtools_open, 3000)

def test_the_menu_entry_is_disabled_in_the_map_view_only(window):
    menu = window.menu_button.menu()
    menu.aboutToShow.emit()
    assert window.devtools_action.isEnabled()
    window.open_map()
    menu.aboutToShow.emit()
    assert not window.devtools_action.isEnabled()
    window.close_map()
    menu.aboutToShow.emit()
    assert window.devtools_action.isEnabled()

def test_it_hides_when_another_node_is_shown_and_returns_with_the_first(window, pages):
    first = window.manager.current_id
    window.open_devtools()
    view = window.devtools_panel.view
    second = second_node(window, pages)
    assert window.manager.current_id == second
    assert not window.devtools_open
    assert window.devtools_panel.attached
    assert window.devtools_panel.inspected is window.manager.page_of(first)
    window.manager.activate(first)
    assert window.devtools_open
    assert window.devtools_panel.view is view

def test_the_content_takes_the_whole_width_while_it_is_hidden_by_a_node_switch(window, pages):
    first = window.manager.current_id
    full = window.content.width()
    window.open_devtools()
    QTest.qWait(50)
    assert window.content.width() < full
    second_node(window, pages)
    QTest.qWait(50)
    assert window.content.width() == full
    window.manager.activate(first)
    QTest.qWait(50)
    assert window.content.width() == full - window.devtools_panel.width()

def test_a_node_opened_in_the_background_does_not_hide_it(window, pages):
    window.open_devtools()
    second_node(window, pages, activate=False)
    assert window.devtools_open

def test_opening_it_on_another_node_moves_it_there(window, pages):
    first = window.manager.current_id
    window.open_devtools()
    second = second_node(window, pages)
    window.open_devtools()
    assert window.devtools_open
    assert window.devtools_panel.inspected is window.manager.page_of(second)
    assert window.manager.page_of(first).devToolsPage() is None
    assert isinstance(window.manager.page_of(second).devToolsPage(), DevToolsPage)
    window.manager.activate(first)
    assert not window.devtools_open

def test_the_shortcut_on_another_node_opens_instead_of_closing(window, pages):
    window.open_devtools()
    second_node(window, pages)
    shortcut(window, "F12")
    assert window.devtools_open
    assert window._devtools_node == window.manager.current_id

def test_the_map_view_hides_it_and_the_page_brings_it_back(window):
    window.open_devtools()
    view = window.devtools_panel.view
    window.open_map()
    assert not window.devtools_open
    assert window.devtools_panel.attached
    assert window.content.width() == window._body.width()
    window.close_map()
    assert window.devtools_open
    assert window.devtools_panel.view is view

def test_it_cannot_be_opened_from_the_map_view(window):
    window.open_map()
    assert window.open_devtools() is False
    shortcut(window, "F12")
    assert not window.devtools_panel.attached
    assert not window.devtools_open

def test_choosing_a_node_in_the_map_returns_without_the_tools_on_other_nodes(window, pages):
    first = window.manager.current_id
    window.open_devtools()
    second = second_node(window, pages)
    window.open_map()
    window._on_map_node_chosen(second)
    assert not window.devtools_open
    window.open_map()
    window._on_map_node_chosen(first)
    assert window.devtools_open

def test_closing_the_inspected_node_closes_it(window, pages):
    window.open_devtools()
    first = window.manager.current_id
    inspected = window.manager.page_of(first)
    second_node(window, pages, activate=False)
    window.manager.close_page(first)
    assert not window.devtools_open
    assert not window.devtools_panel.attached
    assert window._devtools_node is None
    assert window.devtools_panel.view is None
    QTest.qWait(150)
    assert window.manager.current_id != first
    assert inspected is not None

def test_closing_another_node_keeps_it(window, pages):
    window.open_devtools()
    other = second_node(window, pages, activate=False)
    window.manager.close_page(other)
    assert window.devtools_open
    assert window.devtools_panel.attached

def test_closing_the_inspected_node_while_viewing_another_closes_it(window, pages):
    first = window.manager.current_id
    window.open_devtools()
    second_node(window, pages)
    window.manager.close_page(first)
    assert not window.devtools_panel.attached
    assert not window.devtools_open
    QTest.qWait(150)

def test_closing_with_the_close_button_gives_the_focus_back_to_the_page(window, monkeypatch):
    window.open_devtools()
    calls = []
    monkeypatch.setattr(window.view, "setFocus", lambda *args: calls.append(args))
    window.devtools_panel.close_requested.emit()
    assert calls

def test_closing_the_inspected_node_does_not_move_the_focus(window, pages, monkeypatch):
    first = window.manager.current_id
    window.open_devtools()
    second_node(window, pages)
    calls = []
    monkeypatch.setattr(window.view, "setFocus", lambda *args: calls.append(args))
    window.manager.close_page(first)
    assert not window.devtools_open
    assert not calls
    QTest.qWait(100)

def test_closing_from_the_map_view_does_not_focus_the_page(window, monkeypatch):
    window.open_devtools()
    window.open_map()
    calls = []
    monkeypatch.setattr(window.view, "setFocus", lambda *args: calls.append(args))
    window.close_devtools()
    assert not calls

def test_opening_gives_the_focus_to_the_tools(window, monkeypatch):
    calls = []
    monkeypatch.setattr(window.devtools_panel, "focus_view", lambda: calls.append(1))
    window.open_devtools()
    assert calls

def test_an_inspect_request_for_an_unknown_node_is_not_forwarded(window):
    spy = QSignalSpy(window.manager.inspect_requested)
    window.manager._on_inspect_requested(987654)
    assert spy.count() == 0

def test_replacing_the_map_closes_it(window):
    window.open_devtools()
    snapshot = SessionSnapshot(
        (
            SessionPage(1, None, "about:blank", "A", 0.0, 0.0, 1),
            SessionPage(2, 1, "about:blank", "B", 10.0, 10.0, 2),
        ),
        1,
    )
    assert window.manager.replace(snapshot)
    assert not window.devtools_panel.attached
    assert not window.devtools_open
    assert window._devtools_node is None
    QTest.qWait(150)

def test_it_works_again_after_the_map_was_replaced(window):
    window.open_devtools()
    snapshot = SessionSnapshot((SessionPage(1, None, "about:blank", "A", 0.0, 0.0, 1),), 1)
    window.manager.replace(snapshot)
    QTest.qWait(100)
    window.manager.load_pending(window.manager.current_id)
    assert window.open_devtools() is True
    assert window.devtools_open
    assert window.devtools_panel.inspected is window.page

def test_navigating_the_inspected_page_keeps_the_tools_open(window, pages):
    window.open_devtools()
    view = window.devtools_panel.view
    window.navigate(pages["b"])
    assert wait_until(lambda: window.page.title() == "Pagina B")
    assert window.devtools_open
    assert window.devtools_panel.view is view
    assert isinstance(window.page.devToolsPage(), DevToolsPage)

def test_closing_the_window_releases_the_tools(app, pages):
    win = MainWindow()
    show_and_settle(win)
    win.open_devtools()
    inspected = win.page
    win.close()
    assert not win.devtools_panel.attached
    assert inspected.devToolsPage() is None
    QTest.qWait(150)

def test_dragging_the_handle_sets_the_width_and_it_is_remembered(window):
    window.open_devtools()
    window.devtools_panel.width_requested.emit(600)
    assert window.devtools_panel.width() == 600
    window.close_devtools()
    window.open_devtools()
    assert window.devtools_panel.width() == 600

def test_the_width_is_shared_by_every_node_of_the_window(window, pages):
    first = window.manager.current_id
    window.open_devtools()
    window.devtools_panel.width_requested.emit(560)
    second_node(window, pages)
    window.open_devtools()
    assert window.devtools_panel.width() == 560
    window.manager.activate(first)

def test_the_width_never_goes_below_the_minimum(window):
    window.open_devtools()
    window.devtools_panel.width_requested.emit(40)
    assert window.devtools_panel.width() == MIN_WIDTH

def test_the_width_leaves_room_for_the_page(window):
    window.open_devtools()
    window.devtools_panel.width_requested.emit(100000)
    QTest.qWait(50)
    assert window.content.width() >= DEVTOOLS_MIN_PAGE_WIDTH
    assert window.devtools_panel.width() == window._body.width() - DEVTOOLS_MIN_PAGE_WIDTH

def test_a_width_dragged_past_the_limit_is_remembered_as_the_limit(window):
    window.resize(1000, 700)
    QTest.qWait(100)
    window.open_devtools()
    window.devtools_panel.width_requested.emit(100000)
    limit = window.devtools_panel.width()
    assert limit == window._body.width() - DEVTOOLS_MIN_PAGE_WIDTH
    window.resize(1500, 800)
    QTest.qWait(150)
    assert window.devtools_panel.width() == limit

def test_the_panel_stays_hidden_while_no_node_is_active(window, monkeypatch):
    monkeypatch.setattr(PageManager, "current_id", property(lambda self: None))
    window._sync_devtools()
    assert window.devtools_panel.isHidden()

def test_shrinking_the_window_shrinks_the_panel_and_growing_restores_it(window):
    window.resize(1100, 700)
    QTest.qWait(100)
    window.open_devtools()
    window.devtools_panel.width_requested.emit(640)
    assert window.devtools_panel.width() == 640
    window.resize(720, 600)
    assert wait_until(lambda: window.devtools_panel.width() < 640, 3000)
    assert window.devtools_panel.width() >= MIN_WIDTH
    assert window.devtools_panel.width() <= max(MIN_WIDTH, window._body.width() - DEVTOOLS_MIN_PAGE_WIDTH)
    window.resize(1100, 700)
    assert wait_until(lambda: window.devtools_panel.width() == 640, 3000)

def test_dragging_with_the_mouse_resizes_the_panel(window):
    window.open_devtools()
    handle = window.devtools_panel.handle
    QTest.mousePress(handle, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(5, 40))
    QTest.mouseMove(handle, QPoint(-55, 40))
    QTest.mouseRelease(handle, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(-55, 40))
    assert window.devtools_panel.width() == DEFAULT_WIDTH + 60

def test_the_find_bar_stays_inside_the_page_area(window):
    window.open_devtools()
    QTest.qWait(50)
    window.open_find_bar()
    QTest.qWait(50)
    area = window.content.geometry()
    assert window.find_bar.geometry().right() <= area.right()
    assert window.find_bar.geometry().top() >= area.top()

def test_panels_open_over_the_page_area_not_over_the_tools(window):
    window.open_devtools()
    QTest.qWait(50)
    window.open_history()
    QTest.qWait(50)
    area = window.content.geometry()
    panel = window.visible_panel
    assert panel is not None
    assert panel.geometry().right() <= area.right() + 4

def test_a_window_full_screen_keeps_it_open(window):
    window.open_devtools()
    window.toggle_fullscreen()
    assert wait_until(lambda: window.isFullScreen(), 5000)
    assert window.devtools_open
    window.exit_fullscreen()
    assert wait_until(lambda: not window.isFullScreen(), 5000)
    assert window.devtools_open

def test_site_full_screen_hides_it_and_leaving_brings_it_back(window):
    window.open_devtools()
    node_id = window.manager.current_id
    window._on_fullscreen_requested(node_id, FakeRequest(True))
    assert not window.devtools_open
    assert window.devtools_panel.attached
    window._on_fullscreen_requested(node_id, FakeRequest(False))
    assert wait_until(lambda: window.devtools_open, 5000)

def test_it_cannot_be_opened_during_site_full_screen(window):
    node_id = window.manager.current_id
    window._on_fullscreen_requested(node_id, FakeRequest(True))
    assert window.open_devtools() is False
    assert not window.devtools_panel.attached
    window.exit_fullscreen()
    assert wait_until(lambda: not window.isFullScreen(), 5000)

def test_the_context_menu_ends_with_inspect(window, monkeypatch):
    monkeypatch.setattr(type(window.view), "lastContextMenuRequest", lambda self: FakeContextRequest())
    menu = window.view.build_context_menu()
    entries = [action for action in menu.actions() if not action.isSeparator()]
    assert entries[-1].text() == tr("web.inspect")
    assert entries[-2].text() == tr("web.view_source")
    assert menu.actions()[-3].isSeparator()

def test_choosing_inspect_in_the_context_menu_opens_the_tools(window, monkeypatch):
    monkeypatch.setattr(type(window.view), "lastContextMenuRequest", lambda self: FakeContextRequest())
    menu = window.view.build_context_menu()
    spy = QSignalSpy(window.view.inspect_requested)
    menu.actions()[-1].trigger()
    assert spy.count() == 1
    assert window.devtools_open
    assert window.devtools_panel.attached

def test_inspect_asks_the_tools_to_select_the_element(window):
    calls = []
    window.devtools_panel.inspect_element = lambda: calls.append("inspect")
    window.view.inspect_requested.emit()
    assert calls == ["inspect"]
    assert window.devtools_open

def test_inspect_from_a_page_that_is_not_shown_is_ignored(window, pages):
    first = window.manager.current_id
    second_node(window, pages)
    window.manager.inspect_requested.emit(first)
    assert not window.devtools_panel.attached
    assert not window.devtools_open

def test_inspect_while_already_open_keeps_the_same_view(window):
    window.open_devtools()
    view = window.devtools_panel.view
    window.manager.inspect_requested.emit(window.manager.current_id)
    assert window.devtools_panel.view is view
    assert window.devtools_open

def test_a_link_from_the_tools_opens_a_background_child_of_the_inspected_node(window):
    window.open_devtools()
    first = window.manager.current_id
    new_id = window.manager.graph.next_id
    window.devtools_panel.link_requested.emit(QUrl("http://127.0.0.1:9/ajuda"))
    assert new_id in window.manager.graph
    assert window.manager.graph.parent(new_id).id == first
    assert window.manager.current_id == first
    assert window.devtools_open
    QTest.qWait(150)

@pytest.mark.parametrize("address", ["file:///etc/hostname", "javascript:alert(1)", "ftp://exemplo.org/a", "about:blank"])
def test_links_that_are_not_web_pages_are_ignored(window, address):
    window.open_devtools()
    before = len(window.manager.graph)
    window.devtools_panel.link_requested.emit(QUrl(address))
    assert len(window.manager.graph) == before

def test_a_link_without_the_tools_attached_is_ignored(window):
    before = len(window.manager.graph)
    window._on_devtools_link(QUrl("http://127.0.0.1:9/ajuda"))
    assert len(window.manager.graph) == before

def test_a_link_for_a_node_that_no_longer_exists_is_ignored(window):
    before = len(window.manager.graph)
    window._devtools_node = 987654
    window._on_devtools_link(QUrl("http://127.0.0.1:9/ajuda"))
    window._devtools_node = None
    assert len(window.manager.graph) == before

def test_private_windows_have_the_developer_tools_too(app, pages):
    profile = create_private_profile()
    win = MainWindow(profile=profile, private=True)
    show_and_settle(win)
    shortcut(win, "F12")
    assert win.devtools_open
    assert win.devtools_panel.attached
    assert wait_until(lambda: win.devtools_panel.view.url().scheme() == "devtools", 20000)
    assert win.devtools_panel.view.page().profile().isOffTheRecord()
    shortcut(win, "F12")
    assert not win.devtools_open
    win.close()
    win.deleteLater()
    QTest.qWait(200)
    profile.deleteLater()
    QTest.qWait(100)

def test_closing_a_private_window_with_the_tools_open_releases_them(app):
    profile = create_private_profile()
    win = MainWindow(profile=profile, private=True)
    show_and_settle(win)
    win.open_devtools()
    inspected = win.page
    win.close()
    assert inspected.devToolsPage() is None
    win.deleteLater()
    QTest.qWait(200)
    profile.deleteLater()
    QTest.qWait(100)

@pytest.mark.parametrize("code", sorted(CATALOGS))
def test_the_window_texts_follow_the_language(app, code):
    i18n.set_language(code)
    win = MainWindow()
    show_and_settle(win)
    texts = [action.text() for action in win.menu_button.menu().actions() if not action.isSeparator()]
    assert f"{CATALOGS[code]['menu.devtools']}\tF12" in texts
    assert win.devtools_panel.title_label.text() == CATALOGS[code]["devtools.title"]
    win.close()
    QTest.qWait(100)

def test_no_other_shortcut_uses_the_new_keys(window):
    taken = [sequence for sequence in window.shortcuts if sequence in ("F12", "Ctrl+Shift+I")]
    assert sorted(taken) == ["Ctrl+Shift+I", "F12"]
    assert window.shortcuts["F12"] is not window.shortcuts["Ctrl+Shift+I"]
