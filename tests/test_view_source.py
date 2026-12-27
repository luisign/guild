import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QUrl
from PySide6.QtTest import QSignalSpy, QTest
from shiboken6 import delete as delete_qobject

from guild.core.navigation_graph import PageNode
from guild.core.session import snapshot_of
from guild.core.storage import Storage
from guild.i18n import tr
from guild.ui.browser_page import ERROR_NETWORK
from guild.ui.browser_profile import create_private_profile
from guild.ui.main_window import MainWindow
from guild.utils.url_utils import build_search_url, resolve_input
from tests.helpers import free_port, make_page, run_js, serve_directory, show_and_settle, wait_until

PREFIX = "view-source:"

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
    return {name: make_page(tmp_path, f"{name}.html", f"Pagina {name.upper()}") for name in "ab"}

def shortcut(window, sequence):
    window.shortcuts[sequence].activated.emit()

def load(window, url, title):
    window.navigate(url)
    assert wait_until(lambda: window.page.title() == title)

def source_text(window):
    box = {}
    window.page.toPlainText(lambda text: box.setdefault("text", text))
    wait_until(lambda: "text" in box)
    return box.get("text", "")

def open_source(window):
    origin = window.manager.current_id
    assert window.view_source() is True
    assert wait_until(lambda: window.manager.current_id != origin)
    return origin, window.manager.current_id

def menu_action(window, key):
    text = tr(key)
    return next(a for a in window.menu_button.menu().actions() if a.text().split("\t")[0] == text)

@pytest.mark.parametrize(
    "typed, expected",
    [
        ("view-source:https://a.com/x?y=1", "view-source:https://a.com/x?y=1"),
        ("view-source:http://a.com", "view-source:http://a.com"),
        ("view-source:file:///tmp/a.html", "view-source:file:///tmp/a.html"),
        ("VIEW-SOURCE:HTTPS://a.com", "view-source:https://a.com"),
        ("  view-source:https://a.com  ", "view-source:https://a.com"),
    ],
)
def test_a_typed_source_address_is_kept(typed, expected):
    assert resolve_input(typed) == expected

@pytest.mark.parametrize(
    "typed",
    [
        "view-source:",
        "view-source:a.com",
        "view-source:javascript:alert(1)",
        "view-source:view-source:https://a.com",
        "view-source:https://a b.com",
        "view-source:ftp://a.com",
        "view-source:https://",
        "view-source:data:text/html,x",
    ],
)
def test_a_typed_source_address_of_anything_else_becomes_a_search(typed):
    assert resolve_input(typed) == build_search_url(typed)

def test_a_search_template_is_used_for_an_invalid_source_address():
    template = "https://busca.test/?q={query}"
    assert resolve_input("view-source:a.com", template) == build_search_url("view-source:a.com", template)

def test_the_card_of_a_source_page_shows_the_domain_of_the_original():
    node = PageNode(id=1, parent_id=None, order=0, url="view-source:https://www.exemplo.org/a")
    assert node.domain == "exemplo.org"

def test_the_domain_of_a_local_source_is_empty():
    assert PageNode(id=1, parent_id=None, order=0, url="view-source:file:///tmp/a.html").domain == ""

def test_the_prefix_is_recognized_in_any_case():
    assert PageNode(id=1, parent_id=None, order=0, url="VIEW-SOURCE:http://a.com/").domain == "a.com"

def test_a_blank_page_has_no_source(window):
    assert not window.page.can_view_source
    assert not window.can_view_source
    count = len(window.manager.graph)
    assert window.view_source() is False
    assert len(window.manager.graph) == count

def test_a_loaded_page_has_a_source(window, pages):
    load(window, pages["a"], "Pagina A")
    assert window.page.can_view_source
    assert window.can_view_source

def test_ctrl_u_opens_the_source_in_a_new_active_child(window, pages):
    load(window, pages["a"], "Pagina A")
    count = len(window.manager.graph)
    shortcut(window, "Ctrl+U")
    assert wait_until(lambda: len(window.manager.graph) == count + 1)
    node = window.manager.graph.get(window.manager.current_id)
    origin = next(n for n in window.manager.graph.nodes() if n.url == pages["a"])
    assert node.parent_id == origin.id
    assert wait_until(lambda: window.page.url().toString() == PREFIX + pages["a"])
    assert wait_until(lambda: "<h1>Pagina A</h1>" in source_text(window))

def test_the_source_shows_what_the_server_sent_and_not_what_scripts_made(window, tmp_path):
    path = tmp_path / "script.html"
    path.write_text("<!doctype html><title>S</title><h1 id='t'>Original</h1><script>document.getElementById('t').textContent='Mudado'</script>", encoding="utf-8")
    load(window, path.as_uri(), "S")
    open_source(window)
    assert wait_until(lambda: "Original" in source_text(window))
    assert "Mudado</h1>" not in source_text(window)

def test_the_page_that_was_open_stays_untouched(window, pages):
    load(window, pages["a"], "Pagina A")
    origin, source = open_source(window)
    assert origin != source
    assert window.manager.page_of(origin).url().toString() == pages["a"]
    assert window.manager.graph.get(origin).url == pages["a"]

def test_the_source_of_an_http_page_opens_too(window, tmp_path):
    make_page(tmp_path, "h.html", "Pagina H")
    server, port = serve_directory(tmp_path)
    try:
        url = f"http://127.0.0.1:{port}/h.html"
        load(window, url, "Pagina H")
        open_source(window)
        assert wait_until(lambda: window.page.url().toString() == PREFIX + url)
        assert wait_until(lambda: "<h1>Pagina H</h1>" in source_text(window))
    finally:
        server.shutdown()

def test_a_source_page_has_no_source_of_its_own(window, pages):
    load(window, pages["a"], "Pagina A")
    open_source(window)
    assert wait_until(lambda: window.page.url().scheme() == "view-source")
    count = len(window.manager.graph)
    assert not window.can_view_source
    assert window.view_source() is False
    shortcut(window, "Ctrl+U")
    QTest.qWait(300)
    assert len(window.manager.graph) == count

def test_the_map_view_has_no_source(window, pages):
    load(window, pages["a"], "Pagina A")
    window.open_map()
    count = len(window.manager.graph)
    assert not window.can_view_source
    assert window.view_source() is False
    shortcut(window, "Ctrl+U")
    QTest.qWait(300)
    assert len(window.manager.graph) == count

def test_an_error_page_has_no_source(window):
    window.navigate(f"http://127.0.0.1:{free_port()}/")
    assert wait_until(lambda: window.page.error_kind == ERROR_NETWORK)
    assert wait_until(lambda: window.page.displayed_error == ERROR_NETWORK)
    assert not window.page.can_view_source
    assert not window.can_view_source

def test_asking_without_a_source_does_not_ask_the_engine(window):
    spy = QSignalSpy(window.page.child_requested)
    assert window.page.view_source() is False
    QTest.qWait(200)
    assert spy.count() == 0

def test_the_request_is_a_foreground_child_requested_by_the_user(window, pages):
    load(window, pages["a"], "Pagina A")
    seen = []
    window.page.child_requested.connect(lambda request, background: seen.append((request.requestedUrl().toString(), request.isUserInitiated(), background)))
    assert window.page.view_source() is True
    assert wait_until(lambda: seen)
    assert seen == [(PREFIX + pages["a"], True, False)]

def test_the_menu_item_follows_the_page(window, pages):
    action = menu_action(window, "menu.view_source")
    assert action.text() == f"{tr('menu.view_source')}\tCtrl+U"
    window.menu_button.menu().aboutToShow.emit()
    assert not action.isEnabled()
    load(window, pages["a"], "Pagina A")
    window.menu_button.menu().aboutToShow.emit()
    assert action.isEnabled()
    window.open_map()
    window.menu_button.menu().aboutToShow.emit()
    assert not action.isEnabled()

def test_choosing_the_menu_item_opens_the_source(window, pages):
    load(window, pages["a"], "Pagina A")
    window.menu_button.menu().aboutToShow.emit()
    menu_action(window, "menu.view_source").trigger()
    assert wait_until(lambda: window.page.url().toString() == PREFIX + pages["a"])

def test_the_menu_item_is_disabled_on_a_source_page(window, pages):
    load(window, pages["a"], "Pagina A")
    open_source(window)
    assert wait_until(lambda: window.page.url().scheme() == "view-source")
    window.menu_button.menu().aboutToShow.emit()
    assert not menu_action(window, "menu.view_source").isEnabled()

def context_item(window, monkeypatch):
    monkeypatch.setattr(type(window.view), "lastContextMenuRequest", lambda self: FakeContextRequest())
    menu = window.view.build_context_menu()
    return next(a for a in menu.actions() if a.text() == tr("web.view_source"))

def test_the_context_menu_item_is_disabled_on_a_blank_page(window, monkeypatch):
    assert not context_item(window, monkeypatch).isEnabled()

def test_the_context_menu_item_opens_the_source(window, pages, monkeypatch):
    load(window, pages["a"], "Pagina A")
    item = context_item(window, monkeypatch)
    assert item.isEnabled()
    item.trigger()
    assert wait_until(lambda: window.page.url().toString() == PREFIX + pages["a"])

def test_the_context_menu_item_is_disabled_on_a_source_page(window, pages, monkeypatch):
    load(window, pages["a"], "Pagina A")
    open_source(window)
    assert wait_until(lambda: window.page.url().scheme() == "view-source")
    assert not context_item(window, monkeypatch).isEnabled()

def test_the_address_bar_shows_the_source_address_and_submitting_it_keeps_it(window, pages):
    load(window, pages["a"], "Pagina A")
    open_source(window)
    address = PREFIX + pages["a"]
    assert wait_until(lambda: window.address.text() == address)
    window._submit_address(window.address.text())
    QTest.qWait(500)
    assert window.page.url().toString() == address
    assert wait_until(lambda: "<h1>Pagina A</h1>" in source_text(window))

def test_typing_a_source_address_shows_the_source_in_the_same_node(window, pages):
    load(window, pages["a"], "Pagina A")
    node = window.manager.current_id
    count = len(window.manager.graph)
    window._submit_address(PREFIX + pages["a"])
    assert wait_until(lambda: window.page.url().toString() == PREFIX + pages["a"])
    assert window.manager.current_id == node
    assert len(window.manager.graph) == count

def test_a_source_page_has_no_security_badge(window, pages):
    load(window, pages["a"], "Pagina A")
    open_source(window)
    assert wait_until(lambda: window.page.url().scheme() == "view-source")
    assert window.security_label.isHidden()

def test_a_source_page_cannot_be_bookmarked(window, pages):
    load(window, pages["a"], "Pagina A")
    open_source(window)
    assert wait_until(lambda: window.page.url().scheme() == "view-source")
    assert window._saveable_url() is None

def test_the_source_is_not_recorded_in_the_history(app, tmp_path):
    store = Storage(":memory:")
    win = MainWindow(storage=store)
    show_and_settle(win)
    try:
        url = make_page(tmp_path, "a.html", "Pagina A")
        win.navigate(url)
        assert wait_until(lambda: [v.url for v in store.visits()] == [url])
        open_source(win)
        assert wait_until(lambda: win.page.url().scheme() == "view-source")
        assert wait_until(lambda: not win.manager.is_loading(win.manager.current_id))
        QTest.qWait(400)
        assert [v.url for v in store.visits()] == [url]
    finally:
        win.close()
        store.close()

def test_the_source_node_is_kept_in_the_saved_session(window, pages):
    load(window, pages["a"], "Pagina A")
    origin, source = open_source(window)
    assert wait_until(lambda: window.page.url().toString() == PREFIX + pages["a"])
    store = Storage(":memory:")
    try:
        store.save_session(snapshot_of(window.manager.graph))
        loaded = store.load_session()
        assert {p.page_id: (p.parent_id, p.url) for p in loaded.pages}[source] == (origin, PREFIX + pages["a"])
        assert loaded.active_id == source
    finally:
        store.close()

def test_a_restored_source_node_shows_the_source_when_it_is_reached(window, pages):
    load(window, pages["a"], "Pagina A")
    origin, source = open_source(window)
    assert wait_until(lambda: window.page.url().toString() == PREFIX + pages["a"])
    snapshot = snapshot_of(window.manager.graph)
    window.manager.replace(snapshot)
    assert window.manager.is_pending(window.manager.current_id)
    window.manager.load_pending(window.manager.current_id)
    assert wait_until(lambda: window.page.url().toString() == PREFIX + pages["a"])
    assert wait_until(lambda: "<h1>Pagina A</h1>" in source_text(window))

def test_the_tools_stay_with_the_original_page(window, pages):
    load(window, pages["a"], "Pagina A")
    origin = window.manager.current_id
    window.open_devtools()
    assert window.devtools_open
    open_source(window)
    assert not window.devtools_open
    window.manager.activate(origin)
    assert wait_until(lambda: window.devtools_open)

def test_private_windows_have_the_source_too(app, pages):
    profile = create_private_profile()
    win = MainWindow(profile=profile, private=True)
    show_and_settle(win)
    try:
        load(win, pages["a"], "Pagina A")
        shortcut(win, "Ctrl+U")
        assert wait_until(lambda: win.page.url().toString() == PREFIX + pages["a"])
        assert wait_until(lambda: "<h1>Pagina A</h1>" in source_text(win))
    finally:
        win.close()
        delete_qobject(win)
        QTest.qWait(200)
        delete_qobject(profile)
        QTest.qWait(100)

def test_ctrl_u_is_a_window_shortcut(window):
    assert "Ctrl+U" in window.shortcuts
    assert window.shortcuts["Ctrl+U"].key().toString() == "Ctrl+U"

def test_nothing_in_the_page_can_reach_the_source_without_the_user(window, pages):
    load(window, pages["a"], "Pagina A")
    count = len(window.manager.graph)
    run_js(window.page, "window.open('view-source:" + pages["a"] + "')")
    QTest.qWait(500)
    assert len(window.manager.graph) == count

def test_the_card_of_a_source_page_says_it_is_the_source():
    node = PageNode(id=1, parent_id=None, order=0, url="view-source:https://www.exemplo.org/a", title="exemplo.org/a")
    assert node.is_source
    assert node.display_title == tr("page.source_title", title="exemplo.org/a")

def test_a_source_card_without_title_uses_the_domain():
    node = PageNode(id=1, parent_id=None, order=0, url="view-source:https://www.exemplo.org/a")
    assert node.display_title == tr("page.source_title", title="exemplo.org")

def test_a_source_card_without_title_or_domain_uses_the_default_title():
    node = PageNode(id=1, parent_id=None, order=0, url="view-source:file:///tmp/a.html")
    assert node.display_title == tr("page.source_title", title=tr("page.default_title"))

def test_an_ordinary_card_is_not_marked_as_source():
    node = PageNode(id=1, parent_id=None, order=0, url="https://www.exemplo.org/a", title="Exemplo")
    assert not node.is_source
    assert node.display_title == "Exemplo"

@pytest.mark.parametrize("code", ["pt-BR", "en", "es"])
def test_the_source_prefix_follows_the_language(code):
    from guild import i18n
    from guild.i18n import CATALOGS

    i18n.set_language(code)
    try:
        node = PageNode(id=1, parent_id=None, order=0, url="view-source:file:///a.html", title="a.html")
        assert node.display_title == CATALOGS[code]["page.source_title"].format(title="a.html")
    finally:
        i18n.set_language("pt-BR")

def test_the_prefix_is_recognized_in_any_case_by_the_card():
    node = PageNode(id=1, parent_id=None, order=0, url="VIEW-SOURCE:http://a.com/", title="x")
    assert node.is_source
    assert node.display_title == tr("page.source_title", title="x")

@pytest.mark.parametrize(
    "address, allowed",
    [
        ("https://exemplo.org/a", True),
        ("http://exemplo.org/a", True),
        ("file:///tmp/a.html", True),
        ("HTTPS://EXEMPLO.ORG/", True),
        ("about:blank", False),
        ("data:text/html,x", False),
        ("view-source:https://exemplo.org/", False),
        ("ftp://exemplo.org/", False),
        ("chrome://gpu", False),
    ],
)
def test_only_web_and_file_pages_have_a_source(window, monkeypatch, address, allowed):
    monkeypatch.setattr(type(window.page), "url", lambda self: QUrl(address))
    assert window.page.can_view_source is allowed
