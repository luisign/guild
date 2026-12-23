import http.server
import threading
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy, QTest
from guild.ui.main_window import MainWindow
from tests.helpers import click, element_center, make_page, run_js, serve_directory, show_and_settle, wait_until

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    win.activateWindow()
    yield win
    win.close()

def graph(window):
    return window.manager.graph

def check_consistency(window):
    manager = window.manager
    ids = [n.id for n in manager.graph.nodes()]
    assert manager.stack.count() == len(ids)
    for node_id in ids:
        assert manager.stack.indexOf(manager.view_of(node_id)) >= 0
    assert manager.stack.currentWidget() is manager.view_of(manager.current_id)
    assert window.view is manager.view_of(manager.current_id)
    assert window.page is manager.page_of(manager.current_id)

def load(window, tmp_path, name, title):
    window.navigate(make_page(tmp_path, name, title))
    assert wait_until(lambda: window.page.title() == title)

def test_starts_with_one_blank_active_page(window):
    assert len(graph(window)) == 1
    assert graph(window).active.url == "about:blank"
    check_consistency(window)

def test_new_page_is_independent_blank_and_focuses_the_address_bar(window, tmp_path):
    load(window, tmp_path, "a.html", "Pagina A")
    first = window.manager.current_id
    window.new_page()
    assert len(graph(window)) == 2
    new = graph(window).active
    assert new.id != first and new.parent_id is None
    assert wait_until(lambda: window.address.text() == "")
    assert window.address.hasFocus() or not window.isActiveWindow()
    check_consistency(window)

def test_ctrl_t_works_from_the_web_page(window):
    window.view.setFocus()
    QTest.keyClick(window.view, Qt.Key.Key_T, Qt.KeyboardModifier.ControlModifier)
    assert wait_until(lambda: len(graph(window)) == 2)

def test_shortcuts_ignore_key_auto_repeat(window):
    for sequence in ("Ctrl+T", "Ctrl+W", "Ctrl+Tab", "Ctrl+Shift+Tab"):
        assert window.shortcuts[sequence].autoRepeat() is False

def test_switching_pages_keeps_each_pages_state(window, tmp_path):
    long_body = "<div style='height:4000px'>x</div><p id='fim'>fim</p><input id='campo'>"
    window.navigate(make_page(tmp_path, "a.html", "Pagina A", long_body))
    assert wait_until(lambda: window.page.title() == "Pagina A")
    run_js(window.page, "window.scrollTo(0, 1500); document.getElementById('campo').value='digitado'; 0")
    first = window.manager.current_id

    window.new_page()
    load(window, tmp_path, "b.html", "Pagina B")
    second = window.manager.current_id

    window.manager.activate(first)
    assert window.windowTitle().startswith("Pagina A")
    assert run_js(window.page, "window.scrollY") == 1500
    assert run_js(window.page, "document.getElementById('campo').value") == "digitado"
    assert window.address.text().endswith("a.html")

    window.manager.activate(second)
    assert window.windowTitle().startswith("Pagina B")
    assert window.address.text().endswith("b.html")
    check_consistency(window)

def test_nav_buttons_and_security_follow_the_active_page(window, tmp_path):
    load(window, tmp_path, "a.html", "Pagina A")
    load(window, tmp_path, "b.html", "Pagina B")
    assert wait_until(lambda: window.back_button.isEnabled())
    window.new_page()
    assert wait_until(lambda: not window.forward_button.isEnabled())
    window.manager.activate(window.manager.graph.nodes()[0].id)
    assert wait_until(lambda: window.back_button.isEnabled())

class _SlowHandler(http.server.BaseHTTPRequestHandler):
    release = threading.Event()

    def do_GET(self):
        _SlowHandler.release.wait(15)
        body = b"<!doctype html><title>Lenta</title><p>pronto</p>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):
        pass

def test_reload_button_reflects_loading_of_the_active_page(window):
    _SlowHandler.release.clear()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _SlowHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        slow = window.manager.current_id
        window.navigate(f"http://127.0.0.1:{server.server_address[1]}/")
        assert wait_until(lambda: window.reload_button.property("mode") == "stop")
        assert window.manager.is_loading(slow)

        window.new_page()
        assert window.reload_button.property("mode") == "reload"
        window.manager.activate(slow)
        assert window.reload_button.property("mode") == "stop"

        _SlowHandler.release.set()
        assert wait_until(lambda: window.reload_button.property("mode") == "reload")
        assert not window.manager.is_loading(slow)
    finally:
        _SlowHandler.release.set()
        server.shutdown()

def test_ctrl_tab_cycles_by_creation_order(window):
    ids = [window.manager.current_id]
    window.new_page()
    ids.append(window.manager.current_id)
    window.new_page()
    ids.append(window.manager.current_id)

    window.view.setFocus()
    QTest.keyClick(window.view, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
    assert wait_until(lambda: window.manager.current_id == ids[0])
    QTest.keyClick(window.view, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
    assert wait_until(lambda: window.manager.current_id == ids[1])
    window.manager.activate_neighbor(-1)
    assert window.manager.current_id == ids[0]
    window.manager.activate_neighbor(-1)
    assert window.manager.current_id == ids[2]

def test_close_page_goes_back_to_parent_and_frees_the_view(window, tmp_path):
    origin = window.manager.current_id
    child = window.manager.open_page("about:blank", parent_id=origin)
    view = window.manager.view_of(child)
    assert window.manager.current_id == child

    window.close_current_page()
    assert window.manager.current_id == origin
    assert child not in graph(window)
    assert wait_until(lambda: window.manager.stack.indexOf(view) == -1)
    check_consistency(window)

def test_close_with_ctrl_w_from_the_web_page(window):
    window.new_page()
    assert len(graph(window)) == 2
    window.view.setFocus()
    QTest.keyClick(window.view, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
    assert wait_until(lambda: len(graph(window)) == 1)

def test_closing_the_last_page_leaves_an_independent_blank_one(window, tmp_path):
    load(window, tmp_path, "a.html", "Pagina A")
    only = window.manager.current_id
    window.close_current_page()
    assert len(graph(window)) == 1
    node = graph(window).active
    assert node.id != only and node.parent_id is None and node.url == "about:blank"
    assert wait_until(lambda: window.address.text() == "")
    check_consistency(window)

def test_closing_a_background_page_keeps_the_active_one(window):
    origin = window.manager.current_id
    background = window.manager.open_page("about:blank", parent_id=origin, activate=False)
    assert window.manager.current_id == origin
    window.manager.close_page(background)
    assert window.manager.current_id == origin and len(graph(window)) == 1
    check_consistency(window)

def test_closing_unknown_page_is_harmless(window):
    window.manager.close_page(9999)
    assert len(graph(window)) == 1

def test_closing_a_page_reparents_children_on_the_graph(window):
    root = window.manager.current_id
    middle = window.manager.open_page("about:blank", parent_id=root)
    leaf = window.manager.open_page("about:blank", parent_id=middle)
    window.manager.close_page(middle)
    assert graph(window).get(leaf).parent_id == root
    assert window.manager.current_id == leaf
    check_consistency(window)

def test_find_bar_closes_when_switching_pages(window, tmp_path):
    window.navigate(make_page(tmp_path, "t.html", "Texto", "<p>casa casa</p>"))
    assert wait_until(lambda: window.page.title() == "Texto")
    first = window.manager.current_id
    window.open_find_bar()
    window.find_bar.field.setText("casa")
    assert wait_until(lambda: window.find_bar.counter.text() == "1/2")
    window.new_page()
    assert not window.find_bar.isVisible()
    window.manager.activate(first)
    assert not window.find_bar.isVisible()

def test_events_from_background_pages_do_not_touch_the_interface(window, tmp_path):
    first = window.manager.current_id
    load(window, tmp_path, "a.html", "Pagina A")
    background = window.manager.open_page(
        make_page(tmp_path, "b.html", "Pagina B"), parent_id=first, activate=False
    )
    assert wait_until(lambda: graph(window).get(background).title == "Pagina B")
    assert window.windowTitle().startswith("Pagina A")
    assert window.address.text().endswith("a.html")
    assert graph(window).get(background).url.endswith("b.html")

def test_node_title_and_url_follow_navigation_without_new_nodes(window, tmp_path):
    load(window, tmp_path, "a.html", "Pagina A")
    node = graph(window).active
    assert node.title == "Pagina A" and node.url.endswith("a.html")
    load(window, tmp_path, "b.html", "Pagina B")
    assert len(graph(window)) == 1
    assert node.title == "Pagina B" and node.url.endswith("b.html")

_OPENER = (
    "<button id='abrir' onclick=\"window.w = window.open('popup.html', 'login', 'width=400,height=300')\">abrir</button>"
    "<p id='msg'>aguardando</p>"
    "<script>window.addEventListener('message', e => { document.getElementById('msg').textContent = e.data; });</script>"
)
_POPUP = (
    "<button id='enviar' onclick=\"window.opener.postMessage('token-ok', '*'); window.close();\">enviar</button>"
)

def test_login_popup_has_opener_and_closing_it_returns_to_the_origin(window, tmp_path):
    make_page(tmp_path, "popup.html", "Popup", _POPUP)
    make_page(tmp_path, "origem.html", "Origem", _OPENER)
    server, port = serve_directory(tmp_path)
    try:
        window.navigate(f"http://127.0.0.1:{port}/origem.html")
        assert wait_until(lambda: window.page.title() == "Origem")
        QTest.qWait(300)
        origin = window.manager.current_id

        click(window.view, element_center(window.page, "abrir"))
        assert wait_until(lambda: window.page.title() == "Popup")
        popup = window.manager.current_id
        assert popup != origin and graph(window).get(popup).parent_id == origin
        QTest.qWait(300)

        click(window.view, element_center(window.page, "enviar"))
        assert wait_until(lambda: popup not in graph(window))
        assert window.manager.current_id == origin
        assert wait_until(lambda: run_js(window.page, "document.getElementById('msg').textContent") == "token-ok")
        check_consistency(window)
    finally:
        server.shutdown()

def test_ctrl_shift_tab_goes_to_the_previous_page(window):
    first = window.manager.current_id
    window.new_page()
    second = window.manager.current_id
    window.view.setFocus()
    modifiers = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    QTest.keyClick(window.view, Qt.Key.Key_Backtab, modifiers)
    assert wait_until(lambda: window.manager.current_id == first)
    window.manager.activate(second)
    QTest.keyClick(window.view, Qt.Key.Key_Tab, modifiers)
    assert wait_until(lambda: window.manager.current_id == first)

def test_off_the_record_profile_with_many_pages_is_released_in_order(app, tmp_path):
    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtWebEngineCore import QWebEngineProfile
    from shiboken6 import delete as delete_qobject

    messages = []
    previous = qInstallMessageHandler(lambda mode, ctx, msg: messages.append(msg))
    try:
        profile = QWebEngineProfile()
        win = MainWindow(profile=profile)
        show_and_settle(win)
        win.navigate(make_page(tmp_path, "p.html", "Privada"))
        assert wait_until(lambda: win.page.title() == "Privada")
        first = win.manager.current_id
        win.manager.open_page(make_page(tmp_path, "q.html", "Outra"), parent_id=first)
        win.new_page()
        assert all(win.manager.page_of(n.id).profile() is profile for n in win.manager.graph.nodes())
        win.manager.close_page(first)

        win.close()
        delete_qobject(win)
        QTest.qWait(300)
        delete_qobject(profile)
        QTest.qWait(300)
    finally:
        qInstallMessageHandler(previous)
    assert not [m for m in messages if "Release of profile" in m]

def snapshot_of_three(tmp_path):
    from guild.core.session import SessionPage, SessionSnapshot

    urls = {n: make_page(tmp_path, f"{n}.html", f"Pagina {n}") for n in ("a", "b", "c")}
    pages = (
        SessionPage(1, None, urls["a"], "Pagina a", 0.0, 0.0, 1),
        SessionPage(2, 1, urls["b"], "Pagina b", 260.0, 0.0, 2),
        SessionPage(3, 1, urls["c"], "Pagina c", 260.0, 110.0, 3),
    )
    return SessionSnapshot(pages, 2), urls

def test_restore_recreates_every_node_but_loads_only_the_active_page(window, tmp_path):
    snapshot, urls = snapshot_of_three(tmp_path)
    fresh = MainWindow(session=snapshot)
    show_and_settle(fresh)
    try:
        fm = fresh.manager
        assert [n.id for n in fm.graph.nodes()] == [1, 2, 3]
        assert fm.current_id == 2
        assert [fm.is_pending(i) for i in (1, 2, 3)] == [True, False, True]
        assert wait_until(lambda: fresh.page.title() == "Pagina b")
        assert fm.view_of(1).url().isEmpty() and fm.view_of(3).url().isEmpty()
        assert fm.graph.get(1).title == "Pagina a"
        assert fm.stack.count() == 3 and fm.stack.currentWidget() is fm.view_of(2)
    finally:
        fresh.close()

def test_activating_a_restored_page_loads_it_once(window, tmp_path):
    snapshot, urls = snapshot_of_three(tmp_path)
    fresh = MainWindow(session=snapshot)
    show_and_settle(fresh)
    try:
        fm = fresh.manager
        assert wait_until(lambda: fresh.page.title() == "Pagina b")
        started = []
        fm.load_started.connect(started.append)
        fm.activate(3)
        assert not fm.is_pending(3)
        assert wait_until(lambda: fm.page_of(3).title() == "Pagina c")
        fm.activate(2)
        fm.activate(3)
        QTest.qWait(200)
        assert started == [3]
        assert fresh.address.text() == urls["c"]
    finally:
        fresh.close()

def test_restore_announces_pages_in_creation_order_and_the_active_one_once(window, tmp_path):
    from guild.core.page_manager import PageManager

    snapshot, _ = snapshot_of_three(tmp_path)
    manager = PageManager()
    opened, active = [], []
    manager.page_opened.connect(opened.append)
    manager.active_changed.connect(lambda current, previous: active.append((current, previous)))
    assert manager.restore(snapshot) is True
    assert opened == [1, 2, 3]
    assert active == [(2, None)]

def test_restore_only_works_on_an_empty_manager_with_pages(window, tmp_path):
    from guild.core.session import SessionSnapshot

    snapshot, _ = snapshot_of_three(tmp_path)
    assert window.manager.restore(snapshot) is False
    assert len(graph(window)) == 1
    from guild.core.page_manager import PageManager

    assert PageManager().restore(SessionSnapshot((), None)) is False

def test_closing_a_page_that_was_never_loaded_works(window, tmp_path):
    snapshot, _ = snapshot_of_three(tmp_path)
    fresh = MainWindow(session=snapshot)
    show_and_settle(fresh)
    try:
        fresh.manager.close_page(1)
        assert [n.id for n in fresh.manager.graph.nodes()] == [2, 3]
        assert [n.parent_id for n in fresh.manager.graph.nodes()] == [None, None]
        assert fresh.manager.stack.count() == 2
    finally:
        fresh.close()

def test_move_node_updates_the_graph_and_announces_it(window):
    moved = []
    window.manager.node_moved.connect(moved.append)
    node_id = window.manager.current_id
    window.manager.move_node(node_id, 42.0, -7.5)
    assert (graph(window).get(node_id).x, graph(window).get(node_id).y) == (42.0, -7.5)
    assert moved == [node_id]

def test_a_restored_page_reports_its_restored_address_exactly_once(window, tmp_path):
    snapshot, urls = snapshot_of_three(tmp_path)
    fresh = MainWindow(session=snapshot)
    show_and_settle(fresh)
    try:
        fm = fresh.manager
        assert fm.take_restored_url(2) == urls["b"]
        assert fm.take_restored_url(2) is None
        assert fm.take_restored_url(3) is None
        fm.activate(3)
        assert fm.take_restored_url(3) == urls["c"]
        assert fm.take_restored_url(3) is None
    finally:
        fresh.close()

def test_ordinary_pages_have_no_restored_address(window, tmp_path):
    window.navigate(make_page(tmp_path, "r.html", "R"))
    assert wait_until(lambda: window.page.title() == "R")
    assert window.manager.take_restored_url(window.manager.current_id) is None
    assert window.manager.take_restored_url(12345) is None

def test_node_of_finds_the_node_that_owns_a_page(window, tmp_path):
    root = window.manager.current_id
    child = window.manager.open_page("about:blank", parent_id=root)
    assert window.manager.node_of(window.manager.page_of(root)) == root
    assert window.manager.node_of(window.manager.page_of(child)) == child
    other = MainWindow()
    try:
        assert window.manager.node_of(other.manager.current_page) is None
    finally:
        other.close()
    assert window.manager.node_of(None) is None
    window.manager.close_page(child)
    assert window.manager.node_of(window.manager.page_of(root)) == root

def test_a_child_without_content_counts_as_blank(window, tmp_path):
    root = window.manager.current_id
    assert not window.manager.is_blank_child(root)
    child = window.manager.open_page("about:blank", parent_id=root)
    assert window.manager.is_blank_child(child)
    assert wait_until(lambda: window.page.url().toString() == "about:blank")
    assert window.manager.is_blank_child(child)
    window.manager.page_of(child).load(make_page(tmp_path, "c.html", "Conteudo"))
    assert wait_until(lambda: window.manager.page_of(child).title() == "Conteudo")
    assert not window.manager.is_blank_child(child)

def test_a_child_that_has_not_started_loading_counts_as_blank(window):
    root = window.manager.current_id
    child = window.manager.open_page("https://example.invalid/", parent_id=root, load=False)
    assert window.manager.is_blank_child(child)

def test_blank_child_is_false_for_unknown_or_closed_nodes(window):
    root = window.manager.current_id
    child = window.manager.open_page("about:blank", parent_id=root)
    window.manager.close_page(child)
    assert not window.manager.is_blank_child(child)
    assert not window.manager.is_blank_child(9999)

def test_a_page_that_asks_to_print_tells_the_manager_which_one(window):
    first = window.manager.current_id
    window.new_page()
    second = window.manager.current_id
    spy = QSignalSpy(window.manager.print_requested)
    window.manager.page_of(first).printRequested.emit()
    window.manager.page_of(second).printRequested.emit()
    assert [spy.at(i) for i in range(spy.count())] == [[first], [second]]

def test_a_closed_page_cannot_ask_to_print(window):
    root = window.manager.current_id
    child = window.manager.open_page("about:blank", parent_id=root)
    spy = QSignalSpy(window.manager.print_requested)
    window.manager.close_page(child)
    window.manager._on_print_requested(child)
    assert spy.count() == 0
