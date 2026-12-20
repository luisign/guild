import sqlite3
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtTest import QTest
from guild.core.session import SessionPage, SessionSnapshot
from guild.core.storage import NullStorage, Storage
from guild.ui.browser_page import ERROR_NETWORK
from guild.ui.window_manager import WindowManager
from tests.helpers import free_port, make_page, wait_until

@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "dados" / "guild.db"

@pytest.fixture
def launch(app, db_path):
    created = []

    def start(delay=60, **options):
        storage = Storage(db_path)
        manager = WindowManager(storage=storage, save_delay_ms=delay, **options)
        created.append((manager, storage))
        return manager

    yield start
    for manager, storage in created:
        for window in manager.windows:
            window.close()
        QTest.qWait(100)
        storage.close()

@pytest.fixture
def pages(tmp_path):
    return {name: make_page(tmp_path, f"{name}.html", f"Pagina {name.upper()}") for name in "abc"}

def saved(db_path):
    store = Storage(db_path)
    try:
        return store.load_session()
    finally:
        store.close()

def build_map(manager, pages):
    window = manager.open_window(pages["a"])
    assert wait_until(lambda: window.page.title() == "Pagina A")
    a = window.manager.current_id
    b = window.manager.open_page(pages["b"], parent_id=a, activate=False)
    c = window.manager.open_page(pages["c"], parent_id=b)
    graph = window.manager.graph
    assert wait_until(lambda: graph.get(b).title == "Pagina B" and graph.get(c).title == "Pagina C")
    window.manager.move_node(b, 111.0, 222.0)
    window.manager.activate(b)
    return window, a, b, c

def test_a_map_survives_closing_and_reopening(launch, pages, db_path):
    first = launch()
    window, a, b, c = build_map(first, pages)
    before = {n.id: (n.parent_id, n.url, n.title, n.x, n.y, n.order) for n in window.manager.graph.nodes()}
    window.close()
    QTest.qWait(50)

    second = launch()
    restored = second.open_window()
    graph = restored.manager.graph
    assert {n.id: (n.parent_id, n.url, n.title, n.x, n.y, n.order) for n in graph.nodes()} == before
    assert graph.active_id == b
    assert restored.manager.is_pending(a) and restored.manager.is_pending(c)
    assert not restored.manager.is_pending(b)
    assert wait_until(lambda: restored.page.title() == "Pagina B")
    assert wait_until(lambda: restored.address.text() == pages["b"])
    assert not graph.has_unseen

def test_restored_pages_show_their_saved_titles_in_the_map_without_loading(launch, pages):
    first = launch()
    window, a, b, c = build_map(first, pages)
    window.close()
    QTest.qWait(50)

    restored = launch().open_window()
    restored.open_map()
    for node_id, title in ((a, "Pagina A"), (b, "Pagina B"), (c, "Pagina C")):
        item = restored.map_view.item_for(node_id)
        assert item is not None
        assert restored.manager.graph.get(node_id).display_title == title
    assert restored.manager.is_pending(a)

def test_choosing_a_restored_node_in_the_map_loads_it(launch, pages):
    first = launch()
    window, a, b, c = build_map(first, pages)
    window.close()
    QTest.qWait(50)

    restored = launch().open_window()
    assert wait_until(lambda: restored.page.title() == "Pagina B")
    restored.open_map()
    restored.map_view.node_activated.emit(c)
    assert restored.manager.current_id == c and not restored.in_map_mode
    assert wait_until(lambda: restored.page.title() == "Pagina C")
    restored.manager.activate_neighbor(1)
    assert restored.manager.current_id == a
    assert wait_until(lambda: restored.page.title() == "Pagina A")

def test_closing_the_main_window_saves_at_once_even_with_a_long_delay(launch, pages, db_path):
    manager = launch(delay=60_000)
    window = manager.open_window(pages["a"])
    assert wait_until(lambda: window.page.title() == "Pagina A")
    window.manager.open_page(pages["b"], parent_id=window.manager.current_id)
    assert saved(db_path) is None
    window.close()
    snapshot = saved(db_path)
    assert [p.page_id for p in snapshot.pages] == [1, 2] and snapshot.active_id == 2

def test_the_first_state_of_a_fresh_start_is_written_after_the_delay(launch, db_path):
    manager = launch(delay=100)
    manager.open_window()
    assert manager.recorder.dirty
    assert wait_until(lambda: saved(db_path) is not None, 3000)
    snapshot = saved(db_path)
    assert [p.url for p in snapshot.pages] == ["about:blank"]

def test_a_start_address_is_added_as_a_new_root_after_the_restored_map(launch, pages, db_path):
    first = launch()
    window, a, b, c = build_map(first, pages)
    window.close()
    QTest.qWait(50)

    second = launch()
    restored = second.open_window(pages["c"])
    graph = restored.manager.graph
    assert len(graph) == 4
    new = graph.active
    assert new.id not in (a, b, c) and new.parent_id is None and new.url == pages["c"]
    assert all((new.x, new.y) != (n.x, n.y) for n in graph.nodes() if n.id != new.id)
    assert restored.manager.is_pending(a) and restored.manager.is_pending(c)

def test_restoring_can_be_switched_off(launch, pages, db_path):
    first = launch()
    window, *_ = build_map(first, pages)
    window.close()
    QTest.qWait(50)

    second = launch(restore_session=False)
    fresh = second.open_window()
    assert len(fresh.manager.graph) == 1 and fresh.manager.graph.active.url == "about:blank"

def test_only_the_first_window_is_recorded(launch, pages, db_path):
    manager = launch(delay=10_000)
    main = manager.open_window(pages["a"])
    assert wait_until(lambda: main.page.title() == "Pagina A")
    main.open_new_window()
    assert wait_until(lambda: len(manager.windows) == 2)
    other = manager.windows[1]
    assert manager.main_window is main
    other.manager.open_page(pages["b"])
    other.manager.open_page(pages["c"])
    manager.flush_session()
    snapshot = saved(db_path)
    assert [p.url for p in snapshot.pages] == [pages["a"]]

def test_closing_the_main_window_stops_recording_but_keeps_the_other_windows_running(launch, pages, db_path):
    manager = launch(delay=60)
    main = manager.open_window(pages["a"])
    assert wait_until(lambda: main.page.title() == "Pagina A")
    main.open_new_window()
    assert wait_until(lambda: len(manager.windows) == 2)
    other = manager.windows[1]
    main.close()
    assert manager.recorder is None and manager.main_window is None
    final = saved(db_path)
    assert [p.url for p in final.pages] == [pages["a"]]
    other.manager.open_page(pages["b"])
    QTest.qWait(300)
    assert saved(db_path) == final
    third = manager.open_window(source=other)
    assert manager.main_window is None and manager.recorder is None
    third.manager.open_page(pages["c"])
    QTest.qWait(300)
    assert saved(db_path) == final

def test_page_addresses_that_are_not_browsable_are_restored_as_blank(launch, pages, db_path):
    store = Storage(db_path)
    store.save_session(
        SessionSnapshot(
            (
                SessionPage(1, None, "javascript:alert(1)", "Perigo", 0.0, 0.0, 1),
                SessionPage(2, 1, pages["a"], "Pagina A", 260.0, 0.0, 2),
            ),
            1,
        )
    )
    store.close()
    window = launch().open_window()
    assert window.manager.graph.get(1).url == "about:blank"
    assert window.manager.graph.get(2).url == pages["a"]

def test_an_unreachable_page_shows_the_error_page_and_the_rest_still_restores(launch, pages, db_path):
    dead = f"http://127.0.0.1:{free_port()}/"
    store = Storage(db_path)
    store.save_session(
        SessionSnapshot(
            (
                SessionPage(1, None, pages["a"], "Pagina A", 0.0, 0.0, 1),
                SessionPage(2, 1, dead, "Fora do ar", 260.0, 0.0, 2),
            ),
            2,
        )
    )
    store.close()
    window = launch().open_window()
    assert wait_until(lambda: window.page.error_kind == ERROR_NETWORK, 20000)
    assert len(window.manager.graph) == 2
    window.manager.activate(1)
    assert wait_until(lambda: window.page.title() == "Pagina A")

def test_a_storage_that_cannot_be_read_does_not_stop_the_window_from_opening(app, caplog):
    class Broken(NullStorage):
        persistent = True

        def load_session(self):
            raise sqlite3.DatabaseError("quebrado")

        def save_session(self, snapshot):
            raise sqlite3.DatabaseError("quebrado")

    manager = WindowManager(storage=Broken(), save_delay_ms=50)
    with caplog.at_level("WARNING", logger="guild.session"):
        window = manager.open_window()
    try:
        assert len(window.manager.graph) == 1
        assert "quebrado" in caplog.text
        QTest.qWait(300)
        assert manager.recorder is not None
    finally:
        window.close()
        QTest.qWait(100)

def test_without_a_real_storage_nothing_is_recorded_or_restored(app):
    manager = WindowManager()
    window = manager.open_window()
    try:
        assert manager.recorder is None
        assert manager.main_window is window
        manager.flush_session()
    finally:
        window.close()
        QTest.qWait(100)

def test_shutdown_saves_and_closes_every_window(launch, pages, db_path):
    manager = launch(delay=60_000)
    window = manager.open_window(pages["a"])
    assert wait_until(lambda: window.page.title() == "Pagina A")
    window.manager.open_page(pages["b"], parent_id=window.manager.current_id)
    window.open_new_window()
    assert wait_until(lambda: len(manager.windows) == 2)
    manager.shutdown()
    assert manager.windows == []
    assert len(saved(db_path).pages) == 2

def test_a_window_opened_from_another_window_is_never_the_main_one(launch, app):
    from guild.ui.main_window import MainWindow

    manager = launch()
    outsider = MainWindow()
    window = manager.open_window(source=outsider)
    try:
        assert manager.main_window is None and manager.recorder is None
    finally:
        window.close()
        outsider.close()
        QTest.qWait(100)

def test_a_window_opened_without_a_source_after_the_main_one_is_gone_does_not_become_main(launch):
    manager = launch()
    main = manager.open_window()
    main.close()
    QTest.qWait(50)
    later = manager.open_window()
    assert manager.main_window is None and manager.recorder is None
    assert later in manager.windows
