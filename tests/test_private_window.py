import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import Qt, qInstallMessageHandler
from PySide6.QtTest import QSignalSpy, QTest
from shiboken6 import delete as delete_qobject
from shiboken6 import isValid

from guild.core.session import SessionPage, SessionSnapshot
from guild.core.storage import NullStorage, Storage
from guild.ui.browser_profile import create_normal_profile, create_private_profile
from guild.ui.main_window import (
    PRIVATE_BOOKMARKS_MESSAGE,
    PRIVATE_HISTORY_MESSAGE,
    PRIVATE_STAR_MESSAGE,
    MainWindow,
)
from guild.ui.window_manager import CASCADE_OFFSET, WindowManager
from tests.helpers import element_center, make_page, run_js, serve_directory, show_and_settle, wait_until

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
LEFT = Qt.MouseButton.LeftButton

LINKS = """
<style>a,button{display:block;font-size:28px;margin:26px 20px}</style>
<a id="plain" href="b.html">plain</a>
<button id="tab" onclick="window.open('b.html')">tab</button>
"""

@pytest.fixture
def xdg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    return tmp_path

@pytest.fixture
def store(tmp_path):
    database = Storage(tmp_path / "guild.db")
    yield database
    database.close()

@pytest.fixture
def windows(app, store, xdg):
    normal = create_normal_profile()
    manager = WindowManager(profile=normal, storage=store, save_delay_ms=50)
    manager.normal_profile = normal
    yield manager
    manager.shutdown()
    QTest.qWait(200)
    normal.deleteLater()
    QTest.qWait(100)

@pytest.fixture
def pages(tmp_path):
    return {name: make_page(tmp_path, f"{name}.html", f"Pagina {name.upper()}") for name in "abc"}

@pytest.fixture
def lone(app):
    made = []

    def make(private=True, **kwargs):
        profile = create_private_profile() if private else None
        window = MainWindow(profile=profile, private=private, **kwargs)
        made.append((window, profile))
        show_and_settle(window)
        return window

    yield make
    for window, profile in made:
        window.close()
        delete_qobject(window)
        QTest.qWait(200)
        if profile is not None:
            delete_qobject(profile)
    QTest.qWait(100)

def private_of(windows, url="about:blank"):
    window = windows.open_private_window(url)
    show_and_settle(window)
    return window

def test_a_private_window_never_keeps_the_storage_it_was_given(lone, store, pages):
    window = lone(storage=store)
    assert window.private
    assert not window._storage.persistent
    assert isinstance(window._storage, NullStorage)
    assert window.history_recorder is None
    window.navigate(pages["a"])
    assert wait_until(lambda: window.page.title() == "Pagina A")
    QTest.qWait(300)
    window.toggle_bookmark()
    assert store.visits() == [] and store.bookmarks() == []
    assert store.load_session() is None

def test_a_normal_window_is_not_private(lone, pages):
    window = lone(private=False)
    assert not window.private
    assert not window.private_badge.isVisibleTo(window)
    window.navigate(pages["a"])
    assert wait_until(lambda: window.windowTitle() == "Pagina A — Guild")

def test_the_private_window_shows_a_badge_and_says_so_in_the_title(lone, pages):
    window = lone()
    assert window.private_badge.isVisibleTo(window)
    assert window.private_badge.text() == ""
    assert window.private_badge.toolTip() == "Janela privada"
    assert window.private_badge.accessibleName() == "Janela privada"
    image = window.private_badge.pixmap().toImage()
    drawn = sum(1 for x in range(image.width()) for y in range(image.height()) if image.pixelColor(x, y).alpha() > 0)
    assert drawn > 40
    assert window.windowTitle().endswith("Guild (privada)")
    window.navigate(pages["a"])
    assert wait_until(lambda: window.windowTitle() == "Pagina A — Guild (privada)")

def test_the_badge_sits_next_to_the_menu_button(lone):
    window = lone()
    badge, menu = window.private_badge.geometry(), window.menu_button.geometry()
    assert badge.right() < menu.left() + 1
    assert abs(badge.center().y() - menu.center().y()) < 12
    assert window.private_badge.parent() is window.top_bar

def test_the_star_explains_that_private_windows_have_no_favorites(lone, pages):
    window = lone()
    window.navigate(pages["a"])
    assert wait_until(lambda: window.page.title() == "Pagina A")
    assert not window.star_button.isEnabled()
    assert window.star_button.toolTip() == PRIVATE_STAR_MESSAGE
    window.shortcuts["Ctrl+D"].activated.emit()
    assert not window.current_page_bookmarked

def test_the_panels_explain_that_private_windows_keep_nothing(lone):
    window = lone()
    window.open_history()
    assert window.history_panel.empty_label.text() == PRIVATE_HISTORY_MESSAGE
    assert not window.history_panel.clear_button.isEnabled()
    window.open_bookmarks()
    assert window.bookmarks_panel.empty_label.text() == PRIVATE_BOOKMARKS_MESSAGE

def test_the_normal_panels_keep_their_own_message(lone):
    window = lone(private=False, storage=NullStorage())
    window.open_history()
    assert "não está disponível" in window.history_panel.empty_label.text()

def test_a_private_window_ignores_a_saved_session(lone, pages):
    snapshot = SessionSnapshot(
        pages=(
            SessionPage(1, None, pages["a"], "Pagina A", 0.0, 0.0, 0),
            SessionPage(2, 1, pages["b"], "Pagina B", 10.0, 10.0, 1),
        ),
        active_id=2,
    )
    window = lone(session=snapshot)
    assert len(window.manager.graph) == 1
    assert window.manager.graph.active.url == "about:blank"

def test_ctrl_shift_n_and_the_menu_ask_for_a_private_window(lone):
    window = lone(private=False)
    spy = QSignalSpy(window.private_window_requested)
    window.shortcuts["Ctrl+Shift+N"].activated.emit()
    entry = next(a for a in window.menu_button.menu().actions() if a.text().startswith("Nova janela privada"))
    assert entry.isEnabled() and entry.text() == "Nova janela privada\tCtrl+Shift+N"
    entry.trigger()
    assert spy.count() == 2

def test_a_real_key_press_opens_a_private_window(windows):
    origin = windows.open_window()
    show_and_settle(origin)
    QTest.keyClick(origin.view, Qt.Key.Key_N, CTRL | SHIFT)
    assert wait_until(lambda: len(windows.windows) == 2)
    assert [w.private for w in windows.windows] == [False, True]

def test_the_manager_opens_a_private_window_with_its_own_off_the_record_profile(windows):
    origin = windows.open_window()
    show_and_settle(origin)
    origin.open_private_window()
    fresh = windows.windows[-1]
    assert fresh.private and fresh is not origin
    assert fresh.profile.isOffTheRecord()
    assert fresh.profile is not windows.normal_profile
    assert fresh.page.profile() is fresh.profile
    assert origin.page.profile() is windows.normal_profile

def test_each_private_window_gets_a_separate_session(windows):
    first = private_of(windows)
    first.open_private_window()
    second = windows.windows[-1]
    assert second.private and second.profile is not first.profile
    assert second.manager is not first.manager

def test_ctrl_n_inside_a_private_window_opens_a_normal_one(windows):
    first = private_of(windows)
    first.open_new_window()
    other = windows.windows[-1]
    assert not other.private
    assert other.profile is windows.normal_profile

def test_the_new_private_window_follows_the_source_position_and_size(windows):
    origin = windows.open_window()
    show_and_settle(origin)
    origin.resize(900, 600)
    origin.move(100, 80)
    origin.open_private_window()
    fresh = windows.windows[-1]
    assert fresh.size() == origin.size()
    assert fresh.pos() == origin.pos() + CASCADE_OFFSET

def test_a_private_window_is_never_the_main_window(windows):
    private = private_of(windows)
    assert windows.main_window is None
    first = windows.open_window()
    assert windows.main_window is first
    assert first is not private

def test_opening_private_windows_does_not_disturb_the_main_one(windows):
    main = windows.open_window()
    recorder = windows.recorder
    private_of(windows)
    assert windows.main_window is main
    assert windows.recorder is recorder
    assert recorder is not None

def test_private_pages_never_reach_the_saved_session_or_the_history(windows, store, pages):
    main = windows.open_window(pages["a"])
    show_and_settle(main)
    assert wait_until(lambda: main.page.title() == "Pagina A")
    private = private_of(windows, pages["b"])
    assert wait_until(lambda: private.page.title() == "Pagina B")
    private.manager.open_page(pages["c"])
    assert wait_until(lambda: private.page.title() == "Pagina C")
    QTest.qWait(400)
    windows.recorder.save_now()
    snapshot = store.load_session()
    assert {p.url for p in snapshot.pages} == {pages["a"]}
    assert [v.url for v in store.visits()] == [pages["a"]]

def test_closing_a_private_window_does_not_end_the_session(windows, store, pages):
    main = windows.open_window(pages["a"])
    assert wait_until(lambda: main.page.title() == "Pagina A")
    private = private_of(windows)
    private.close()
    QTest.qWait(200)
    assert windows.main_window is main
    assert windows.recorder is not None
    main.manager.open_page(pages["b"])
    assert wait_until(lambda: len(store.load_session().pages) == 2)

def test_a_private_window_does_not_restore_the_previous_session(app, tmp_path, pages, xdg):
    database = tmp_path / "again.db"
    first_store = Storage(database)
    first = WindowManager(storage=first_store, save_delay_ms=50)
    window = first.open_window(pages["a"])
    assert wait_until(lambda: window.page.title() == "Pagina A")
    assert wait_until(lambda: first_store.load_session() is not None)
    window.close()
    QTest.qWait(150)
    first.shutdown()
    first_store.close()

    second_store = Storage(database)
    second = WindowManager(storage=second_store)
    try:
        private = second.open_private_window()
        show_and_settle(private)
        assert len(private.manager.graph) == 1
        assert private.manager.graph.active.url == "about:blank"
        assert second.main_window is None
    finally:
        second.shutdown()
        second_store.close()


def test_a_normal_window_still_records_with_a_private_one_open(windows, store, pages):
    private = private_of(windows, pages["b"])
    assert wait_until(lambda: private.page.title() == "Pagina B")
    windows.open_window(pages["a"])
    assert wait_until(lambda: [v.url for v in store.visits()] == [pages["a"]])

@pytest.fixture
def served(tmp_path):
    directory = tmp_path / "site"
    directory.mkdir()
    make_page(directory, "p.html", "Servida")
    server, port = serve_directory(directory)
    yield f"http://127.0.0.1:{port}/p.html"
    server.shutdown()

def remember(window):
    run_js(window.page, "localStorage.setItem('chave','valor'); document.cookie='c=1; max-age=9999'; 1")

def recall(window):
    return run_js(window.page, "JSON.stringify([localStorage.getItem('chave'), document.cookie])")

def test_what_a_private_window_stores_is_invisible_to_everything_else(windows, served):
    normal = windows.open_window(served)
    assert wait_until(lambda: normal.page.title() == "Servida")
    first = private_of(windows, served)
    assert wait_until(lambda: first.page.title() == "Servida")
    first.open_private_window()
    second = windows.windows[-1]
    second.navigate(served)
    assert wait_until(lambda: second.page.title() == "Servida")

    remember(first)
    assert recall(first) == '["valor","c=1"]'
    assert recall(second) == '[null,""]'
    assert recall(normal) == '[null,""]'

def test_what_a_normal_window_stores_is_invisible_to_a_private_one(windows, served):
    normal = windows.open_window(served)
    assert wait_until(lambda: normal.page.title() == "Servida")
    remember(normal)
    private = private_of(windows, served)
    assert wait_until(lambda: private.page.title() == "Servida")
    assert recall(private) == '[null,""]'

def test_a_new_private_window_starts_clean_after_the_previous_one_closed(windows, served):
    first = private_of(windows, served)
    assert wait_until(lambda: first.page.title() == "Servida")
    remember(first)
    first.close()
    QTest.qWait(300)
    second = private_of(windows, served)
    assert wait_until(lambda: second.page.title() == "Servida")
    assert recall(second) == '[null,""]'

def test_closing_a_private_window_deletes_its_profile_after_the_pages(windows, pages):
    private = private_of(windows, pages["a"])
    assert wait_until(lambda: private.page.title() == "Pagina A")
    profile = private.profile
    assert isValid(profile)
    private.close()
    assert wait_until(lambda: not isValid(profile), 3000)
    assert windows.windows == []
    assert windows._private_users == {}

def test_the_normal_profile_is_never_deleted_with_a_normal_window(windows):
    window = windows.open_window()
    show_and_settle(window)
    window.close()
    QTest.qWait(300)
    assert isValid(windows.normal_profile)

def test_windows_opened_by_a_private_page_share_its_profile_until_the_last_closes(windows, tmp_path):
    make_page(tmp_path, "b.html", "Pagina B")
    url = make_page(tmp_path, "links.html", "Links", LINKS)
    origin = private_of(windows, url)
    assert wait_until(lambda: origin.page.title() == "Links")
    QTest.qWait(300)
    target = origin.view.focusProxy() or origin.view
    QTest.mouseClick(target, LEFT, SHIFT, element_center(origin.page, "plain"))
    assert wait_until(lambda: len(windows.windows) == 2)
    child = windows.windows[-1]
    assert child.private and child.profile is origin.profile
    assert child.page.profile() is origin.profile
    assert wait_until(lambda: child.page.title() == "Pagina B")

    profile = origin.profile
    origin.close()
    QTest.qWait(300)
    assert isValid(profile)
    assert child.page.profile() is profile
    child.close()
    assert wait_until(lambda: not isValid(profile), 3000)

def test_window_open_from_a_private_page_in_a_new_window_stays_private(windows, tmp_path):
    make_page(tmp_path, "b.html", "Pagina B")
    url = make_page(tmp_path, "links.html", "Links", LINKS)
    origin = private_of(windows, url)
    assert wait_until(lambda: origin.page.title() == "Links")
    windows.open_private_window(url, source=origin)
    assert [w.private for w in windows.windows] == [True, True]

def test_windows_opened_by_a_normal_page_stay_normal(windows, tmp_path):
    make_page(tmp_path, "b.html", "Pagina B")
    url = make_page(tmp_path, "links.html", "Links", LINKS)
    origin = windows.open_window(url)
    assert wait_until(lambda: origin.page.title() == "Links")
    QTest.qWait(300)
    target = origin.view.focusProxy() or origin.view
    QTest.mouseClick(target, LEFT, SHIFT, element_center(origin.page, "plain"))
    assert wait_until(lambda: len(windows.windows) == 2)
    assert not windows.windows[-1].private

def test_a_private_window_closes_cleanly_with_several_pages(app, tmp_path):
    messages = []
    previous = qInstallMessageHandler(lambda mode, ctx, msg: messages.append(msg))
    manager = WindowManager()
    try:
        window = manager.open_private_window(make_page(tmp_path, "a.html", "A"))
        show_and_settle(window)
        assert wait_until(lambda: window.page.title() == "A")
        first = window.manager.current_id
        window.manager.open_page(make_page(tmp_path, "b.html", "B"), parent_id=first)
        window.new_page()
        window.manager.close_page(first)
        profile = window.profile
        window.close()
        assert wait_until(lambda: not isValid(profile), 3000)
        QTest.qWait(300)
    finally:
        qInstallMessageHandler(previous)
    assert not [m for m in messages if "Release of profile" in m]

def test_shutdown_removes_every_private_window_and_profile(app, tmp_path):
    messages = []
    previous = qInstallMessageHandler(lambda mode, ctx, msg: messages.append(msg))
    manager = WindowManager()
    try:
        first = manager.open_private_window(make_page(tmp_path, "a.html", "A"))
        manager.open_private_window(source=first)
        manager.open_window()
        profiles = [w.profile for w in manager.windows if w.private]
        assert len(profiles) == 2
        QTest.qWait(300)
        manager.shutdown()
        gone = not any(isValid(p) for p in profiles)
        QTest.qWait(300)
    finally:
        qInstallMessageHandler(previous)
    assert manager.windows == []
    assert gone
    assert not [m for m in messages if "Release of profile" in m]

def test_a_private_window_leaves_no_trace_on_disk(app, xdg, tmp_path, served):
    manager = WindowManager()
    window = manager.open_private_window(served)
    show_and_settle(window)
    assert wait_until(lambda: window.page.title() == "Servida")
    remember(window)
    QTest.qWait(500)
    manager.shutdown()
    QTest.qWait(300)
    for name in ("data", "config", "cache"):
        assert not (xdg / name).exists()
