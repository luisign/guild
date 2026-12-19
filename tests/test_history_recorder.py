import sqlite3
import sys
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtTest import QSignalSpy, QTest

from guild.core.history_recorder import HistoryRecorder
from guild.core.storage import Storage
from guild.ui.browser_page import ERROR_CERTIFICATE, ERROR_NETWORK
from guild.ui.main_window import MainWindow
from guild.ui.window_manager import WindowManager
from tests.helpers import free_port, make_page, show_and_settle, wait_until

class FakePage:
    def __init__(self):
        self.address = ""
        self.error_kind = None

    def url(self):
        return QUrl(self.address)

class FakeNode:
    def __init__(self):
        self.title = ""

class FakeGraph:
    def __init__(self):
        self.nodes = {}

    def get(self, node_id):
        return self.nodes[node_id]

    def __contains__(self, node_id):
        return node_id in self.nodes

class FakeManager(QObject):
    load_finished = Signal(int, bool)
    title_changed = Signal(int, str)
    page_closed = Signal(int)

    def __init__(self):
        super().__init__()
        self.graph = FakeGraph()
        self.pages = {}
        self.loading = set()
        self.restored = {}

    def add(self, node_id=1):
        self.graph.nodes[node_id] = FakeNode()
        self.pages[node_id] = FakePage()

    def page_of(self, node_id):
        return self.pages[node_id]

    def is_loading(self, node_id):
        return node_id in self.loading

    def take_restored_url(self, node_id):
        return self.restored.pop(node_id, None)

    def finish(self, address, title="", node_id=1, ok=True):
        self.pages[node_id].address = address
        self.graph.nodes[node_id].title = title
        self.load_finished.emit(node_id, ok)

    def retitle(self, title, node_id=1):
        self.graph.nodes[node_id].title = title
        self.title_changed.emit(node_id, title)

@pytest.fixture
def storage():
    store = Storage(":memory:")
    yield store
    store.close()

@pytest.fixture
def fake(storage):
    manager = FakeManager()
    manager.add()
    recorder = HistoryRecorder(manager, storage, manager)
    manager.recorder = recorder
    return manager

def urls(storage):
    return [v.url for v in storage.visits()]

def test_a_finished_load_records_url_and_title(fake, storage):
    fake.finish("https://example.com/a", "Exemplo")
    visits = storage.visits()
    assert [(v.url, v.title) for v in visits] == [("https://example.com/a", "Exemplo")]

def test_file_and_http_urls_are_recorded(fake, storage):
    fake.finish("file:///tmp/a.html", "A")
    fake.finish("http://example.com/", "B")
    assert urls(storage) == ["http://example.com/", "file:///tmp/a.html"]

@pytest.mark.parametrize("address", ["about:blank", "chrome-error://chromewebdata/", "data:text/html,x", "view-source:https://a.com", ""])
def test_internal_addresses_are_not_recorded(fake, storage, address):
    fake.finish(address, "x")
    assert storage.visits() == []

def test_failed_loads_are_not_recorded(fake, storage):
    fake.finish("https://example.com/a", "x", ok=False)
    assert storage.visits() == []

@pytest.mark.parametrize("kind", [ERROR_NETWORK, ERROR_CERTIFICATE])
def test_error_pages_are_not_recorded(fake, storage, kind):
    fake.pages[1].error_kind = kind
    fake.finish("https://example.com/a", "Erro")
    assert storage.visits() == []

def test_reloading_the_same_address_is_not_a_new_visit(fake, storage):
    fake.finish("https://example.com/a", "A")
    fake.finish("https://example.com/a", "A")
    fake.finish("https://example.com/a", "A")
    assert len(storage.visits()) == 1

def test_returning_to_an_earlier_address_is_a_new_visit(fake, storage):
    fake.finish("https://example.com/a", "A")
    fake.finish("https://example.com/b", "B")
    fake.finish("https://example.com/a", "A")
    assert urls(storage) == ["https://example.com/a", "https://example.com/b", "https://example.com/a"]

def test_a_failed_load_in_between_does_not_hide_the_next_visit(fake, storage):
    fake.finish("https://example.com/a", "A")
    fake.finish("https://example.com/b", "B", ok=False)
    fake.finish("https://example.com/b", "B")
    assert urls(storage) == ["https://example.com/b", "https://example.com/a"]

def test_leaving_for_an_internal_page_and_coming_back_counts_again(fake, storage):
    fake.finish("https://example.com/a", "A")
    fake.finish("about:blank")
    fake.finish("https://example.com/a", "A")
    assert urls(storage) == ["https://example.com/a", "https://example.com/a"]

def test_each_page_is_tracked_separately(fake, storage):
    fake.add(2)
    fake.finish("https://example.com/a", "A", node_id=1)
    fake.finish("https://example.com/a", "A", node_id=2)
    fake.finish("https://example.com/a", "A", node_id=1)
    assert len(storage.visits()) == 2

def test_closing_a_page_forgets_it(fake, storage):
    fake.finish("https://example.com/a", "A")
    fake.page_closed.emit(1)
    fake.finish("https://example.com/a", "A")
    assert len(storage.visits()) == 2

def test_a_restored_page_load_is_not_a_visit(fake, storage):
    fake.restored[1] = "https://example.com/a"
    fake.finish("https://example.com/a", "A")
    assert storage.visits() == []

def test_restored_load_can_still_be_followed_by_real_visits(fake, storage):
    fake.restored[1] = "https://example.com/a"
    fake.finish("https://example.com/a", "A")
    fake.finish("https://example.com/a", "A")
    assert storage.visits() == []
    fake.finish("https://example.com/b", "B")
    assert urls(storage) == ["https://example.com/b"]

def test_a_failed_restored_load_does_not_leave_a_marker(fake, storage):
    fake.restored[1] = "https://example.com/a"
    fake.finish("https://example.com/a", "A", ok=False)
    fake.finish("https://example.com/a", "A")
    assert urls(storage) == ["https://example.com/a"]

def test_title_changes_after_load_update_the_visit(fake, storage):
    fake.finish("https://example.com/a", "Antes")
    fake.retitle("Depois")
    assert [v.title for v in storage.visits()] == ["Depois"]

def test_title_changes_update_only_the_latest_visit_of_that_page(fake, storage):
    fake.finish("https://example.com/a", "A")
    fake.finish("https://example.com/b", "B")
    fake.retitle("B2")
    assert [(v.url, v.title) for v in storage.visits()] == [
        ("https://example.com/b", "B2"),
        ("https://example.com/a", "A"),
    ]

def test_title_changes_while_loading_are_left_to_the_load_end(fake, storage):
    fake.finish("https://example.com/a", "A")
    fake.loading.add(1)
    fake.retitle("Intermediário")
    assert [v.title for v in storage.visits()] == ["A"]

def test_title_changes_of_an_unfinished_navigation_do_not_touch_the_old_visit(fake, storage):
    fake.finish("https://example.com/a", "A")
    fake.pages[1].address = "https://example.com/b"
    fake.retitle("Título de B")
    assert [v.title for v in storage.visits()] == ["A"]

def test_an_empty_title_does_not_erase_the_stored_one(fake, storage):
    fake.finish("https://example.com/a", "A")
    fake.retitle("")
    assert [v.title for v in storage.visits()] == ["A"]

def test_title_changes_of_a_restored_page_create_nothing(fake, storage):
    fake.restored[1] = "https://example.com/a"
    fake.finish("https://example.com/a", "A")
    fake.retitle("Novo")
    assert storage.visits() == []

def test_title_changes_for_unknown_pages_are_ignored(fake, storage):
    fake.title_changed.emit(99, "x")
    assert storage.visits() == []

def test_a_title_change_after_the_page_was_removed_is_ignored(fake, storage, monkeypatch):
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *args: errors.append(args))
    fake.finish("https://example.com/a", "A")
    del fake.graph.nodes[1]
    fake.title_changed.emit(1, "x")
    assert [v.title for v in storage.visits()] == ["A"]
    assert errors == []

class BrokenStorage:
    persistent = True

    def add_visit(self, url, title=""):
        raise sqlite3.OperationalError("database is locked")

    def update_visit_title(self, visit_id, title):
        raise sqlite3.OperationalError("database is locked")

def test_storage_errors_on_add_are_logged_and_swallowed(caplog):
    manager = FakeManager()
    manager.add()
    HistoryRecorder(manager, BrokenStorage(), manager)
    with caplog.at_level("WARNING", logger="guild.history"):
        manager.finish("https://example.com/a", "A")
    assert "registrar a visita" in caplog.text

class FlakyStorage(BrokenStorage):
    def add_visit(self, url, title=""):
        return 7

def test_storage_errors_on_title_update_are_logged_and_swallowed(caplog):
    manager = FakeManager()
    manager.add()
    HistoryRecorder(manager, FlakyStorage(), manager)
    manager.finish("https://example.com/a", "A")
    with caplog.at_level("WARNING", logger="guild.history"):
        manager.retitle("B")
    assert "atualizar o título" in caplog.text

@pytest.fixture
def window(app, storage):
    win = MainWindow(storage=storage)
    show_and_settle(win)
    yield win
    win.close()

def finished_count(window):
    spy = QSignalSpy(window.manager.load_finished)
    return spy

def test_real_navigation_is_recorded_with_its_title(window, storage, tmp_path):
    window.navigate(make_page(tmp_path, "a.html", "Pagina A"))
    assert wait_until(lambda: [v.title for v in storage.visits()] == ["Pagina A"])
    assert storage.visits()[0].url.endswith("/a.html")

def test_the_blank_start_page_is_not_recorded(window, storage):
    QTest.qWait(400)
    assert storage.visits() == []

def test_real_reload_is_not_a_new_visit(window, storage, tmp_path):
    window.navigate(make_page(tmp_path, "a.html", "Pagina A"))
    assert wait_until(lambda: len(storage.visits()) == 1)
    spy = finished_count(window)
    window.view.reload()
    assert wait_until(lambda: spy.count() >= 1)
    QTest.qWait(200)
    assert len(storage.visits()) == 1

def test_real_back_and_forward_record_each_arrival(window, storage, tmp_path):
    a = make_page(tmp_path, "a.html", "Pagina A")
    b = make_page(tmp_path, "b.html", "Pagina B")
    window.navigate(a)
    assert wait_until(lambda: len(storage.visits()) == 1)
    window.navigate(b)
    assert wait_until(lambda: len(storage.visits()) == 2)
    window.view.back()
    assert wait_until(lambda: len(storage.visits()) == 3)
    assert [v.title for v in storage.visits()] == ["Pagina A", "Pagina B", "Pagina A"]

def test_real_failed_load_is_not_recorded(window, storage):
    window.navigate(f"http://127.0.0.1:{free_port()}/")
    assert wait_until(lambda: window.page.error_kind == ERROR_NETWORK)
    QTest.qWait(300)
    assert storage.visits() == []

def test_real_title_set_by_script_after_load_updates_the_visit(window, storage, tmp_path):
    page = make_page(tmp_path, "t.html", "Inicial", "<script>setTimeout(()=>{document.title='Final'},500)</script>")
    window.navigate(page)
    assert wait_until(lambda: [v.title for v in storage.visits()] == ["Final"])
    assert len(storage.visits()) == 1

def test_a_window_without_persistent_storage_has_no_recorder(app, tmp_path):
    win = MainWindow()
    show_and_settle(win)
    try:
        assert win.history_recorder is None
    finally:
        win.close()

def test_every_normal_window_records(app, tmp_path, storage):
    manager = WindowManager(storage=storage, restore_session=False)
    a = make_page(tmp_path, "a.html", "Pagina A")
    b = make_page(tmp_path, "b.html", "Pagina B")
    first = manager.open_window(a)
    second = manager.open_window(b)
    try:
        assert wait_until(lambda: sorted(v.title for v in storage.visits()) == ["Pagina A", "Pagina B"])
    finally:
        first.close()
        second.close()
        QTest.qWait(100)

def test_restoring_a_session_does_not_add_visits(app, tmp_path):
    db = tmp_path / "guild.db"
    a = make_page(tmp_path, "a.html", "Pagina A")
    b = make_page(tmp_path, "b.html", "Pagina B")

    store = Storage(db)
    first = WindowManager(storage=store, save_delay_ms=60)
    window = first.open_window(a)
    assert wait_until(lambda: window.page.title() == "Pagina A")
    window.manager.open_page(b)
    assert wait_until(lambda: window.page.title() == "Pagina B")
    assert wait_until(lambda: len(store.visits()) == 2)
    window.close()
    QTest.qWait(100)
    store.close()

    store = Storage(db)
    second = WindowManager(storage=store, save_delay_ms=60)
    reopened = second.open_window()
    try:
        assert wait_until(lambda: reopened.page.title() == "Pagina B")
        QTest.qWait(400)
        assert len(store.visits()) == 2
        reopened.manager.activate(reopened.manager.graph.roots()[0].id)
        assert wait_until(lambda: reopened.page.title() == "Pagina A")
        QTest.qWait(400)
        assert len(store.visits()) == 2
    finally:
        reopened.close()
        QTest.qWait(100)
        store.close()
