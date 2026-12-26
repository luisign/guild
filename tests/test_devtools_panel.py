import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QColor, QEnterEvent
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication
from shiboken6 import delete as delete_qobject
from shiboken6 import isValid

from guild import i18n
from guild.i18n import CATALOGS, tr
from guild.ui import theme
from guild.ui.browser_profile import create_private_profile
from guild.ui.devtools_panel import (
    DEFAULT_WIDTH,
    HANDLE_WIDTH,
    MIN_WIDTH,
    DevToolsHandle,
    DevToolsPage,
    DevToolsPanel,
)
from tests.helpers import wait_until

LEFT = Qt.MouseButton.LeftButton
RIGHT = Qt.MouseButton.RightButton
NO_MOD = Qt.KeyboardModifier.NoModifier
LINK = QWebEnginePage.NavigationType.NavigationTypeLinkClicked
FORM = QWebEnginePage.NavigationType.NavigationTypeFormSubmitted

@pytest.fixture
def profile(app):
    value = create_private_profile()
    yield value
    QTest.qWait(100)
    value.deleteLater()
    QTest.qWait(100)

@pytest.fixture
def make_inspected(profile):
    made = []

    def build():
        page = QWebEnginePage(profile)
        page.setHtml("<!doctype html><title>alvo</title><h1>alvo</h1>", QUrl("file:///alvo/alvo.html"))
        made.append(page)
        return page

    yield build
    for page in made:
        if isValid(page):
            page.deleteLater()
    QTest.qWait(100)

@pytest.fixture
def panel(app, make_inspected):
    widget = DevToolsPanel()
    yield widget
    widget.detach()
    widget.deleteLater()
    QTest.qWait(100)

def devtools_loaded(panel):
    return wait_until(lambda: panel.view is not None and panel.view.url().scheme() == "devtools", 20000)

class FakeNewWindow:
    def __init__(self, url):
        self._url = QUrl(url)

    def requestedUrl(self):
        return self._url

def test_the_panel_starts_hidden_and_detached(panel):
    assert panel.isHidden()
    assert not panel.attached
    assert panel.inspected is None
    assert panel.view is None

def test_default_and_minimum_widths_are_sensible():
    assert MIN_WIDTH < DEFAULT_WIDTH
    assert HANDLE_WIDTH >= 6

def test_the_header_shows_the_title_and_a_close_button(panel):
    assert panel.title_label.text() == tr("devtools.title")
    assert panel.close_button.toolTip() == tr("devtools.close")
    assert panel.close_button.accessibleName() == tr("devtools.close")
    assert panel.handle.toolTip() == tr("devtools.resize")

def test_the_close_button_asks_to_close(panel):
    spy = QSignalSpy(panel.close_requested)
    panel.close_button.click()
    assert spy.count() == 1

def test_attaching_loads_the_developer_tools_for_the_page(panel, make_inspected):
    page = make_inspected()
    panel.attach(page)
    assert panel.attached
    assert panel.inspected is page
    assert isinstance(page.devToolsPage(), DevToolsPage)
    assert devtools_loaded(panel)

def test_the_developer_tools_use_the_profile_of_the_inspected_page(panel, make_inspected, profile):
    page = make_inspected()
    panel.attach(page)
    assert panel.view.page().profile().isOffTheRecord() == profile.isOffTheRecord()
    assert panel.view.page().profile().storageName() == profile.storageName()

def test_detaching_releases_the_page_and_the_view(panel, make_inspected):
    page = make_inspected()
    panel.attach(page)
    assert devtools_loaded(panel)
    panel.detach()
    assert not panel.attached
    assert panel.view is None
    assert page.devToolsPage() is None

def test_detaching_takes_the_view_out_of_the_layout_hides_and_deletes_it(panel, make_inspected):
    panel.attach(make_inspected())
    view = panel.view
    assert panel._column.count() == 2
    panel.detach()
    assert panel._column.count() == 1
    assert view.isHidden()
    assert wait_until(lambda: not isValid(view), 5000)

@pytest.mark.parametrize("name", ["light", "dark"])
def test_the_view_has_the_surface_color_as_background(panel, make_inspected, name):
    theme.apply(name)
    panel.attach(make_inspected())
    assert panel.view.page().backgroundColor() == QColor(theme.PALETTE["surface"])

def test_the_documented_sizes(app):
    assert DEFAULT_WIDTH == 480
    assert MIN_WIDTH == 280

def test_a_finished_inspection_is_not_repeated_by_a_later_load(panel, make_inspected):
    page = make_inspected()
    calls = []
    page.triggerAction = lambda action, *args: calls.append(action)
    panel.attach(page)
    panel.inspect_element()
    assert wait_until(lambda: len(calls) == 1, 20000)
    panel._on_loaded(True)
    assert len(calls) == 1

def test_detaching_twice_is_harmless(panel, make_inspected):
    panel.attach(make_inspected())
    panel.detach()
    panel.detach()
    assert not panel.attached

def test_detaching_without_attaching_is_harmless(panel):
    panel.detach()
    assert not panel.attached

def test_attaching_to_another_page_releases_the_first(panel, make_inspected):
    first, second = make_inspected(), make_inspected()
    panel.attach(first)
    panel.attach(second)
    assert first.devToolsPage() is None
    assert isinstance(second.devToolsPage(), DevToolsPage)
    assert panel.inspected is second

def test_attaching_again_to_the_same_page_starts_a_fresh_view(panel, make_inspected):
    page = make_inspected()
    panel.attach(page)
    old_view = panel.view
    panel.attach(page)
    assert panel.view is not old_view
    assert isinstance(page.devToolsPage(), DevToolsPage)

def test_detaching_after_the_inspected_page_was_deleted_does_not_fail(panel, make_inspected):
    page = make_inspected()
    panel.attach(page)
    panel.detach()
    panel.attach(page)
    delete_qobject(page)
    panel.detach()
    assert not panel.attached

def test_the_developer_tools_view_has_no_native_context_menu(panel, make_inspected):
    panel.attach(make_inspected())
    assert panel.view.contextMenuPolicy() == Qt.ContextMenuPolicy.NoContextMenu

def test_the_view_takes_the_space_under_the_header(panel, make_inspected):
    panel.setFixedWidth(DEFAULT_WIDTH)
    panel.resize(DEFAULT_WIDTH, 500)
    panel.show()
    panel.attach(make_inspected())
    QTest.qWait(100)
    assert panel.view.geometry().top() >= panel.header.geometry().bottom()
    assert panel.view.geometry().left() >= panel.handle.geometry().right()
    assert panel.view.width() == DEFAULT_WIDTH - HANDLE_WIDTH

def test_focusing_the_view_without_attaching_does_nothing(panel):
    panel.focus_view()
    assert panel.view is None

def test_asking_to_inspect_before_the_tools_load_waits_for_them(panel, make_inspected):
    page = make_inspected()
    calls = []
    page.triggerAction = lambda action, *args: calls.append(action)
    panel.attach(page)
    panel.inspect_element()
    assert calls == []
    assert wait_until(lambda: calls == [QWebEnginePage.WebAction.InspectElement], 20000)

def test_asking_to_inspect_after_the_tools_loaded_acts_at_once(panel, make_inspected):
    page = make_inspected()
    panel.attach(page)
    assert wait_until(lambda: panel._loaded, 20000)
    calls = []
    page.triggerAction = lambda action, *args: calls.append(action)
    panel.inspect_element()
    assert calls == [QWebEnginePage.WebAction.InspectElement]

def test_asking_to_inspect_without_a_page_does_nothing(panel):
    panel.inspect_element()
    assert not panel._inspect_pending

def test_a_pending_inspection_is_dropped_when_detaching(panel, make_inspected):
    page = make_inspected()
    calls = []
    page.triggerAction = lambda action, *args: calls.append(action)
    panel.attach(page)
    panel.inspect_element()
    panel.detach()
    assert not panel._inspect_pending
    QTest.qWait(300)
    assert calls == []

def test_links_clicked_inside_the_tools_are_handed_over_instead_of_followed(profile):
    page = DevToolsPage(profile)
    spy = QSignalSpy(page.link_requested)
    assert page.acceptNavigationRequest(QUrl("https://docs.exemplo.org/x"), LINK, True) is False
    assert spy.count() == 1
    assert spy.at(0)[0].toString() == "https://docs.exemplo.org/x"
    page.deleteLater()

def test_other_navigations_away_from_the_tools_are_blocked_silently(profile):
    page = DevToolsPage(profile)
    spy = QSignalSpy(page.link_requested)
    assert page.acceptNavigationRequest(QUrl("https://docs.exemplo.org/x"), FORM, True) is False
    assert spy.count() == 0
    page.deleteLater()

def test_the_tools_own_addresses_and_subframes_are_allowed(profile):
    page = DevToolsPage(profile)
    assert page.acceptNavigationRequest(QUrl("devtools://devtools/bundled/inspector.html"), LINK, True) is True
    assert page.acceptNavigationRequest(QUrl("about:blank"), LINK, True) is True
    assert page.acceptNavigationRequest(QUrl("https://exemplo.org/frame"), LINK, False) is True
    page.deleteLater()

def test_new_windows_asked_by_the_tools_are_handed_over(profile):
    page = DevToolsPage(profile)
    spy = QSignalSpy(page.link_requested)
    page._on_new_window(FakeNewWindow("https://exemplo.org/nova"))
    assert spy.count() == 1
    assert spy.at(0)[0].toString() == "https://exemplo.org/nova"
    page.deleteLater()

def test_a_window_opened_by_a_script_in_the_tools_is_handed_over(profile):
    view = QWebEngineView()
    page = DevToolsPage(profile, view)
    view.setPage(page)
    spy = QSignalSpy(page.link_requested)
    page.setHtml("<!doctype html><title>x</title>", QUrl("file:///alvo/janela.html"))
    assert wait_until(lambda: not page.isLoading() and page.url().scheme() == "file", 20000)
    page.runJavaScript("window.open('http://127.0.0.1:9/nova')")
    assert wait_until(lambda: spy.count() == 1, 20000)
    assert spy.at(0)[0].toString() == "http://127.0.0.1:9/nova"
    view.deleteLater()
    QTest.qWait(100)

def test_the_panel_forwards_links_from_its_page(panel, make_inspected):
    panel.attach(make_inspected())
    spy = QSignalSpy(panel.link_requested)
    panel.view.page()._on_new_window(FakeNewWindow("https://exemplo.org/a"))
    assert spy.count() == 1

@pytest.fixture
def handle(app):
    parent = DevToolsPanel()
    parent.setFixedWidth(400)
    parent.resize(400, 300)
    parent.show()
    QTest.qWait(50)
    yield parent.handle
    parent.deleteLater()
    QTest.qWait(50)

def test_the_handle_has_the_horizontal_resize_cursor_and_a_fixed_width(handle):
    assert handle.cursor().shape() == Qt.CursorShape.SplitHCursor
    assert handle.width() == HANDLE_WIDTH

def test_dragging_the_handle_to_the_left_asks_for_a_wider_panel(handle):
    spy = QSignalSpy(handle.dragged)
    QTest.mousePress(handle, LEFT, NO_MOD, QPoint(5, 50))
    QTest.mouseMove(handle, QPoint(-45, 50))
    assert spy.count() >= 1
    assert spy.at(spy.count() - 1)[0] == 450
    QTest.mouseRelease(handle, LEFT, NO_MOD, QPoint(-45, 50))

def test_dragging_the_handle_to_the_right_asks_for_a_narrower_panel(handle):
    spy = QSignalSpy(handle.dragged)
    QTest.mousePress(handle, LEFT, NO_MOD, QPoint(5, 50))
    QTest.mouseMove(handle, QPoint(65, 50))
    assert spy.at(spy.count() - 1)[0] == 340
    QTest.mouseRelease(handle, LEFT, NO_MOD, QPoint(65, 50))

def test_moving_without_pressing_asks_for_nothing(handle):
    spy = QSignalSpy(handle.dragged)
    QTest.mouseMove(handle, QPoint(2, 50))
    QTest.mouseMove(handle, QPoint(-30, 50))
    assert spy.count() == 0

def test_releasing_the_handle_ends_the_drag(handle):
    QTest.mousePress(handle, LEFT, NO_MOD, QPoint(5, 50))
    assert handle.dragging
    QTest.mouseRelease(handle, LEFT, NO_MOD, QPoint(5, 50))
    assert not handle.dragging
    spy = QSignalSpy(handle.dragged)
    QTest.mouseMove(handle, QPoint(-40, 50))
    assert spy.count() == 0

def test_other_mouse_buttons_do_not_drag_the_handle(handle):
    spy = QSignalSpy(handle.dragged)
    QTest.mousePress(handle, RIGHT, NO_MOD, QPoint(5, 50))
    QTest.mouseMove(handle, QPoint(-45, 50))
    assert not handle.dragging
    assert spy.count() == 0
    QTest.mouseRelease(handle, RIGHT, NO_MOD, QPoint(-45, 50))

def test_the_panel_relays_the_drag_as_a_width_request(app):
    panel = DevToolsPanel()
    panel.setFixedWidth(300)
    panel.resize(300, 300)
    panel.show()
    QTest.qWait(50)
    spy = QSignalSpy(panel.width_requested)
    QTest.mousePress(panel.handle, LEFT, NO_MOD, QPoint(5, 20))
    QTest.mouseMove(panel.handle, QPoint(-15, 20))
    assert spy.at(spy.count() - 1)[0] == 320
    QTest.mouseRelease(panel.handle, LEFT, NO_MOD, QPoint(-15, 20))
    panel.deleteLater()
    QTest.qWait(50)

@pytest.mark.parametrize("name", ["light", "dark"])
def test_the_handle_paints_in_both_themes(handle, name):
    theme.apply(name)
    image = handle.grab().toImage()
    assert image.width() == HANDLE_WIDTH
    center = image.pixelColor(image.width() // 2, image.height() // 2)
    edge = image.pixelColor(image.width() // 2, 2)
    assert center != edge

def grip_color(handle):
    return handle.grab().toImage().pixelColor(handle.width() // 2, handle.height() // 2)

def test_the_grip_is_highlighted_while_the_mouse_is_over_the_handle_only(handle):
    idle = grip_color(handle)
    point = QPointF(5, 20)
    QApplication.sendEvent(handle, QEnterEvent(point, point, point))
    hovered = grip_color(handle)
    assert hovered != idle
    QApplication.sendEvent(handle, QEvent(QEvent.Type.Leave))
    assert grip_color(handle) == idle

def test_the_grip_is_highlighted_while_dragging_without_hover(handle):
    idle = grip_color(handle)
    QTest.mousePress(handle, LEFT, NO_MOD, QPoint(5, 20))
    dragging = grip_color(handle)
    assert dragging != idle
    QTest.mouseRelease(handle, LEFT, NO_MOD, QPoint(5, 20))
    assert grip_color(handle) == idle

def test_the_grip_uses_the_accent_color_when_active(handle):
    handle._hover = True
    assert grip_color(handle) == QColor(theme.PALETTE["accent"])

def test_the_handle_grip_changes_while_hovering(handle):
    before = handle.grab().toImage().pixelColor(handle.width() // 2, handle.height() // 2)
    handle._hover = True
    handle.update()
    after = handle.grab().toImage().pixelColor(handle.width() // 2, handle.height() // 2)
    assert before != after

@pytest.mark.parametrize("code", sorted(CATALOGS))
def test_the_panel_texts_follow_the_language(app, code):
    i18n.set_language(code)
    widget = DevToolsPanel()
    assert widget.title_label.text() == CATALOGS[code]["devtools.title"]
    assert widget.close_button.toolTip() == CATALOGS[code]["devtools.close"]
    assert widget.handle.toolTip() == CATALOGS[code]["devtools.resize"]
    widget.deleteLater()
    QTest.qWait(50)
