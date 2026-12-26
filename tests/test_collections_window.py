import sqlite3
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy, QTest

from guild.core.map_collections import MAX_COLLECTIONS
from guild.core.session import SessionPage, SessionSnapshot
from guild.core.storage import Storage
from guild.i18n import tr
from guild.ui.browser_profile import create_normal_profile
from guild.ui.main_window import MainWindow
from guild.ui.map_choice_dialog import ASK, NOTICE
from guild.ui.window_manager import WindowManager
from tests.helpers import make_page, show_and_settle, wait_until

ENTER = Qt.Key.Key_Return

@pytest.fixture(autouse=True)
def xdg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    return tmp_path

@pytest.fixture
def make_manager(app, xdg):
    made = []

    def build(store, restore_session=False, save_delay_ms=60):
        profile = create_normal_profile()
        manager = WindowManager(
            profile=profile, storage=store, restore_session=restore_session, save_delay_ms=save_delay_ms
        )
        made.append((manager, profile))
        return manager

    def dispose(manager):
        for index, (candidate, profile) in enumerate(made):
            if candidate is manager:
                manager.shutdown()
                QTest.qWait(200)
                profile.deleteLater()
                QTest.qWait(100)
                del made[index]
                return

    build.dispose = dispose
    yield build
    for manager, _ in list(made):
        dispose(manager)

@pytest.fixture
def storage():
    store = Storage(":memory:")
    yield store
    store.close()

@pytest.fixture
def pages(tmp_path):
    return {name: make_page(tmp_path, f"{name}.html", f"Pagina {name.upper()}") for name in "abc"}

@pytest.fixture
def window(app, storage):
    win = MainWindow(storage=storage)
    show_and_settle(win)
    yield win
    win.close()

def snap(urls, active=1):
    items = tuple(
        SessionPage(i, None if i == 1 else 1, url, f"P{i}", float(i * 10), float(i * 5), i)
        for i, url in enumerate(urls, start=1)
    )
    return SessionSnapshot(items, active)

def seed(storage, name, urls=("about:blank", "about:blank"), active=1, when=None):
    return storage.save_collection(name, snap(urls, active), when=when)

def make_map(window, count=2):
    for _ in range(count - 1):
        window.manager.open_page("about:blank", activate=False)

def urls_of(window):
    return [node.url for node in window.manager.graph.nodes()]

def save_current(window, name):
    window.open_map()
    window.collections_menu.save_as_button.click()
    assert window.name_dialog.isVisible()
    window.name_dialog.field.setText(name)
    window.name_dialog.confirm_button.click()

def open_row(window, collection_id):
    window.collections_panel.collection_chosen.emit(collection_id)

def collection_named(storage, name):
    return next(c for c in storage.collections() if c.name == name)

def test_the_rail_only_exists_in_map_mode(window):
    assert not window.collections_menu.isVisible()
    window.open_map()
    assert window.collections_menu.isVisible()
    window.close_map()
    assert not window.collections_menu.isVisible()

def test_the_rail_sits_discreetly_in_the_top_left_of_the_map(window):
    window.open_map()
    menu, area = window.collections_menu, window.content.geometry()
    assert menu.geometry().left() + menu._pad == area.left() + 10
    assert menu.geometry().top() + menu._pad == area.top() + 10
    assert menu.width() == 190

def test_the_rail_follows_the_window_when_it_is_resized(window):
    window.open_map()
    window.resize(window.width() + 120, window.height() + 80)
    QTest.qWait(50)
    menu, area = window.collections_menu, window.content.geometry()
    assert menu.geometry().left() + menu._pad == area.left() + 10

def test_the_rail_shows_an_unsaved_blank_map_as_unsaved(window):
    window.open_map()
    menu = window.collections_menu
    assert menu.name_label.full_text == tr("collections.unsaved_map")
    assert menu.collections_button.text() == f"Coleções (0/{MAX_COLLECTIONS})"
    assert menu.save_as_button.text() == tr("collections.save_map")
    assert not menu.save_button.isVisibleTo(menu)

def test_the_rail_counts_saved_collections(window, storage):
    seed(storage, "Um")
    seed(storage, "Dois")
    window.open_map()
    assert window.collections_menu.collections_button.text() == f"Coleções (2/{MAX_COLLECTIONS})"

def test_private_windows_have_no_rail_and_no_collections(app, storage):
    seed(storage, "Um")
    private = MainWindow(storage=storage, private=True)
    show_and_settle(private)
    try:
        private.open_map()
        assert not private.collections_menu.isVisible()
        private.open_collections()
        assert not private.collections_panel.isVisible()
        private.save_map()
        private.save_map_as()
        private.open_collection(1)
        assert not private.name_dialog.isVisible()
        assert not private.choice_dialog.isVisible()
        assert storage.collections()[0].name == "Um"
    finally:
        private.close()

def test_a_window_whose_database_failed_cannot_save_but_still_opens_the_map(app):
    win = MainWindow()
    show_and_settle(win)
    try:
        win.open_map()
        assert win.collections_menu.isVisible()
        assert not win.collections_menu.save_as_button.isEnabled()
        win.save_map_as()
        assert not win.name_dialog.isVisible()
    finally:
        win.close()

def test_saving_a_new_map_asks_for_a_name_and_stores_it(window, storage):
    make_map(window, 3)
    save_current(window, "  Pesquisa   TCC ")
    assert not window.name_dialog.isVisible()
    saved = storage.collections()
    assert [c.name for c in saved] == ["Pesquisa TCC"]
    assert saved[0].page_count == 3
    origin = window.map_tracker.origin
    assert origin is not None and origin.id == saved[0].id
    assert not window.map_tracker.unsaved
    assert window.collections_menu.name_label.full_text == "Pesquisa TCC"
    assert window.collections_menu.collections_button.text() == f"Coleções (1/{MAX_COLLECTIONS})"

def test_the_name_dialog_covers_the_map_with_the_scrim_and_has_the_focus(window):
    window.open_map()
    window.collections_menu.save_as_button.click()
    assert window.panel_scrim.isVisible()
    assert window.visible_dialog is window.name_dialog
    assert window.name_dialog.title.text() == tr("collections.name.save_title")
    assert window.name_dialog.confirm_button.text() == tr("collections.name.save_confirm")

def test_cancelling_the_name_dialog_saves_nothing_and_closes_the_scrim(window, storage):
    make_map(window)
    window.open_map()
    window.collections_menu.save_as_button.click()
    window.name_dialog.cancel_button.click()
    assert not window.name_dialog.isVisible()
    assert not window.panel_scrim.isVisible()
    assert storage.collections() == []
    assert window.map_tracker.origin is None

def test_escape_and_a_click_on_the_scrim_close_the_name_dialog(window):
    window.open_map()
    window.collections_menu.save_as_button.click()
    QTest.keyClick(window.name_dialog.field, Qt.Key.Key_Escape)
    assert not window.name_dialog.isVisible()
    window.collections_menu.save_as_button.click()
    window.panel_scrim.pressed.emit()
    assert not window.name_dialog.isVisible()
    assert not window.panel_scrim.isVisible()

def test_a_taken_name_cannot_be_confirmed(window, storage):
    seed(storage, "Pesquisa")
    window.open_map()
    window.collections_menu.save_as_button.click()
    window.name_dialog.field.setText("pesquisa")
    assert not window.name_dialog.confirm_button.isEnabled()
    assert window.name_dialog.error.text() == tr("collections.error.taken")

def test_a_name_taken_by_someone_else_in_the_meantime_is_reported_in_the_dialog(window, storage):
    window.open_map()
    window.collections_menu.save_as_button.click()
    seed(storage, "Pesquisa")
    window.name_dialog.field.setText("Pesquisa")
    window.name_dialog.confirm_button.click()
    assert window.name_dialog.isVisible()
    assert window.name_dialog.error.text() == tr("collections.error.taken")
    assert len(storage.collections()) == 1

def test_a_full_set_of_collections_shows_a_notice_instead_of_asking_for_a_name(window, storage):
    for index in range(MAX_COLLECTIONS):
        seed(storage, f"Mapa {index}")
    make_map(window)
    window.open_map()
    window.collections_menu.save_as_button.click()
    assert not window.name_dialog.isVisible()
    assert window.choice_dialog.isVisible()
    assert window.choice_dialog.state == NOTICE
    assert window.choice_dialog.title.text() == tr("collections.full.title")
    assert len(storage.collections()) == MAX_COLLECTIONS

def test_the_notice_only_offers_to_close_and_closing_it_changes_nothing(window, storage):
    for index in range(MAX_COLLECTIONS):
        seed(storage, f"Mapa {index}")
    window.open_map()
    window.collections_menu.save_as_button.click()
    window.choice_dialog.cancel_button.click()
    assert not window.choice_dialog.isVisible()
    assert not window.panel_scrim.isVisible()
    assert len(storage.collections()) == MAX_COLLECTIONS

def test_a_collection_deleted_makes_room_again(window, storage):
    for index in range(MAX_COLLECTIONS):
        seed(storage, f"Mapa {index}")
    window.open_map()
    storage.delete_collection(collection_named(storage, "Mapa 0").id)
    window.collections_menu.save_as_button.click()
    assert window.name_dialog.isVisible()

def test_the_last_slot_is_taken_even_if_the_set_filled_up_while_the_name_dialog_was_open(window, storage):
    for index in range(MAX_COLLECTIONS - 1):
        seed(storage, f"Mapa {index}")
    make_map(window)
    window.open_map()
    window.collections_menu.save_as_button.click()
    seed(storage, "Intruso")
    window.name_dialog.field.setText("Meu mapa")
    window.name_dialog.confirm_button.click()
    assert not window.name_dialog.isVisible()
    assert window.choice_dialog.isVisible() and window.choice_dialog.state == NOTICE
    assert len(storage.collections()) == MAX_COLLECTIONS
    assert "Meu mapa" not in [c.name for c in storage.collections()]

def test_a_failing_write_keeps_the_name_dialog_open_with_an_error(window, storage, monkeypatch):
    window.open_map()
    window.collections_menu.save_as_button.click()
    window.name_dialog.field.setText("Mapa")

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disco cheio")

    monkeypatch.setattr(storage, "save_collection", broken)
    window.name_dialog.confirm_button.click()
    assert window.name_dialog.isVisible()
    assert window.name_dialog.error.text() == tr("collections.error.failed")
    assert window.map_tracker.origin is None

def test_a_map_that_is_not_saved_automatically_is_never_stored(window, storage, pages):
    window.navigate(pages["a"])
    assert wait_until(lambda: window.page.title() == "Pagina A")
    window.open_map()
    make_map(window, 3)
    QTest.qWait(300)
    assert storage.collections() == []

def test_the_rail_marks_a_saved_map_as_modified_after_an_edit_and_offers_save(window):
    make_map(window)
    save_current(window, "Mapa")
    menu = window.collections_menu
    assert not menu.save_button.isVisibleTo(menu)
    window.manager.open_page("about:blank", activate=False)
    assert window.map_tracker.unsaved
    assert menu.save_button.isVisibleTo(menu)
    assert menu.status_label.text() == tr("collections.modified")
    assert menu.save_as_button.text() == tr("collections.save_as")

def test_save_updates_the_open_collection_without_asking_a_name_or_using_a_slot(window, storage):
    make_map(window)
    save_current(window, "Mapa")
    window.manager.open_page("about:blank", activate=False)
    window.collections_menu.save_button.click()
    assert not window.name_dialog.isVisible()
    assert len(storage.collections()) == 1
    assert storage.collections()[0].page_count == 3
    assert not window.map_tracker.unsaved
    assert not window.collections_menu.save_button.isVisibleTo(window.collections_menu)

def test_save_updates_the_time_so_the_collection_moves_to_the_top(window, storage):
    old = seed(storage, "Antiga", when=1000)
    seed(storage, "Nova", when=2000)
    open_row(window, old.id)
    window.open_map()
    window.manager.open_page("about:blank", activate=False)
    window.collections_menu.save_button.click()
    assert [c.name for c in storage.collections()][0] == "Antiga"

def test_save_as_makes_a_new_collection_and_the_map_now_belongs_to_it(window, storage):
    make_map(window)
    save_current(window, "Primeira")
    window.manager.open_page("about:blank", activate=False)
    window.collections_menu.save_as_button.click()
    assert window.name_dialog.isVisible()
    assert window.name_dialog.field.text() == ""
    window.name_dialog.field.setText("Segunda")
    window.name_dialog.confirm_button.click()
    assert sorted(c.name for c in storage.collections()) == ["Primeira", "Segunda"]
    assert window.map_tracker.origin.name == "Segunda"
    first = collection_named(storage, "Primeira")
    assert first.page_count == 2
    assert not window.map_tracker.unsaved

def test_a_save_into_a_collection_deleted_elsewhere_asks_for_a_new_name(window, storage):
    make_map(window)
    save_current(window, "Mapa")
    storage.delete_collection(window.map_tracker.origin.id)
    window.manager.open_page("about:blank", activate=False)
    window.collections_menu.save_button.click()
    assert window.name_dialog.isVisible()
    assert window.map_tracker.origin is None

def test_a_failing_update_shows_a_notice_and_keeps_the_map_unsaved(window, storage, monkeypatch):
    make_map(window)
    save_current(window, "Mapa")
    window.manager.open_page("about:blank", activate=False)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disco cheio")

    monkeypatch.setattr(storage, "update_collection", broken)
    window.collections_menu.save_button.click()
    assert window.choice_dialog.isVisible() and window.choice_dialog.state == NOTICE
    assert window.choice_dialog.title.text() == tr("collections.failed.title")
    assert window.map_tracker.unsaved

def test_the_collections_button_opens_the_panel_over_the_map(window, storage):
    seed(storage, "Um")
    window.open_map()
    window.collections_menu.collections_button.click()
    assert window.collections_panel.isVisible()
    assert window.panel_scrim.isVisible()
    assert [row.title for row in window.collections_panel.rows] == ["Um"]
    assert window.in_map_mode

def test_opening_the_panel_closes_other_panels_and_dialogs(window, storage):
    seed(storage, "Um")
    window.open_history()
    window.open_collections()
    assert window.visible_panel is window.collections_panel
    assert not window.history_panel.isVisible()
    window.open_map()
    window.collections_menu.save_as_button.click()
    window.open_collections()
    assert not window.name_dialog.isVisible()
    assert window.collections_panel.isVisible()

def test_opening_a_collection_when_nothing_would_be_lost_replaces_the_map_without_asking(window, storage):
    target = seed(storage, "Destino", ("about:blank", "about:blank", "about:blank"))
    window.open_map()
    window.open_collections()
    open_row(window, target.id)
    assert not window.choice_dialog.isVisible()
    assert len(urls_of(window)) == 3
    assert window.map_tracker.origin.id == target.id
    assert not window.map_tracker.unsaved
    assert not window.collections_panel.isVisible()
    assert not window.panel_scrim.isVisible()
    assert window.in_map_mode

def test_opening_happens_in_the_same_window(make_manager, storage):
    manager = make_manager(storage)
    first = manager.open_window()
    target = seed(storage, "Destino")
    count = len(manager.windows)
    first.open_collection(target.id)
    assert len(manager.windows) == count
    assert first.map_tracker.origin.id == target.id

def test_a_map_of_a_collection_opened_from_the_page_view_loads_the_active_page(window, storage, pages):
    target = seed(storage, "Destino", (pages["a"], pages["b"]), active=2)
    window.open_collection(target.id)
    assert not window.in_map_mode
    assert wait_until(lambda: window.page.title() == "Pagina B")
    other = next(node for node in window.manager.graph.nodes() if node.url == pages["a"])
    assert window.manager.page_of(other.id) is None or not window.manager.page_of(other.id).url().toString()

def test_pages_of_a_collection_opened_in_map_mode_stay_unloaded_until_chosen(window, storage, pages):
    target = seed(storage, "Destino", (pages["a"], pages["b"]), active=2)
    window.open_map()
    window.open_collection(target.id)
    QTest.qWait(400)
    assert window.in_map_mode
    for node in window.manager.graph.nodes():
        page = window.manager.page_of(node.id)
        assert page is None or page.url().toString() in ("", "about:blank")
    chosen = next(node for node in window.manager.graph.nodes() if node.url == pages["a"])
    window.map_view.node_activated.emit(chosen.id)
    assert not window.in_map_mode
    assert wait_until(lambda: window.page.title() == "Pagina A")

def test_closing_the_map_loads_the_active_page_of_the_opened_collection(window, storage, pages):
    target = seed(storage, "Destino", (pages["a"], pages["b"]), active=2)
    window.open_map()
    window.open_collection(target.id)
    window.close_map()
    assert wait_until(lambda: window.page.title() == "Pagina B")

def test_opening_the_collection_that_is_already_open_and_untouched_just_closes_the_panel(window, storage):
    target = seed(storage, "Destino")
    window.open_collection(target.id)
    window.manager.activate(window.manager.graph.nodes()[1].id)
    window.open_collections()
    window.collections_panel.collection_chosen.emit(target.id)
    assert not window.collections_panel.isVisible()
    assert window.manager.current_id == window.manager.graph.nodes()[1].id

def test_a_stale_collection_id_refreshes_the_panel_instead_of_failing(window, storage):
    gone = seed(storage, "Some")
    window.open_collections()
    storage.delete_collection(gone.id)
    window.collections_panel.collection_chosen.emit(gone.id)
    assert window.collections_panel.isVisible()
    assert window.collections_panel.rows == []
    assert not window.choice_dialog.isVisible()

def test_a_collection_that_cannot_be_read_shows_a_notice_and_keeps_the_current_map(window, storage, monkeypatch):
    target = seed(storage, "Destino", ("about:blank", "about:blank", "about:blank"))
    before = urls_of(window)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("falha")

    monkeypatch.setattr(storage, "load_collection", broken)
    window.open_collection(target.id)
    assert window.choice_dialog.isVisible() and window.choice_dialog.state == NOTICE
    assert window.choice_dialog.title.text() == tr("collections.open_failed.title")
    assert urls_of(window) == before

def test_a_collection_that_vanishes_while_opening_shows_the_notice(window, storage, monkeypatch):
    target = seed(storage, "Destino")
    monkeypatch.setattr(storage, "load_collection", lambda collection_id: None)
    window.open_collection(target.id)
    assert window.choice_dialog.isVisible()
    assert window.choice_dialog.title.text() == tr("collections.open_failed.title")

def test_a_new_map_with_content_asks_before_it_is_replaced(window, storage):
    target = seed(storage, "Destino", ("about:blank", "about:blank", "about:blank"))
    make_map(window)
    window.open_map()
    window.open_collections()
    open_row(window, target.id)
    dialog = window.choice_dialog
    assert dialog.isVisible() and dialog.state == ASK
    assert "Destino" in dialog.body.text()
    assert dialog.save_button.text() == tr("collections.save_map")
    assert len(urls_of(window)) == 2
    assert window.map_tracker.origin is None

def test_cancelling_the_question_keeps_the_current_map_and_the_origin(window, storage):
    target = seed(storage, "Destino")
    make_map(window, 3)
    window.open_map()
    open_row(window, target.id)
    window.choice_dialog.cancel_button.click()
    assert not window.choice_dialog.isVisible()
    assert not window.panel_scrim.isVisible()
    assert len(urls_of(window)) == 3
    assert window.map_tracker.origin is None

def test_escape_on_the_question_is_the_same_as_cancel(window, storage):
    target = seed(storage, "Destino")
    make_map(window, 3)
    window.open_map()
    open_row(window, target.id)
    QTest.keyClick(window.choice_dialog, Qt.Key.Key_Escape)
    assert not window.choice_dialog.isVisible()
    assert len(urls_of(window)) == 3
    window.open_collection(target.id)
    window.panel_scrim.pressed.emit()
    assert not window.choice_dialog.isVisible()
    assert len(urls_of(window)) == 3

def test_discarding_opens_the_collection_and_drops_the_unsaved_map(window, storage):
    target = seed(storage, "Destino", ("about:blank", "about:blank", "about:blank", "about:blank"))
    make_map(window, 2)
    window.open_map()
    open_row(window, target.id)
    window.choice_dialog.discard_button.click()
    assert not window.choice_dialog.isVisible()
    assert len(urls_of(window)) == 4
    assert window.map_tracker.origin.id == target.id
    assert [c.name for c in storage.collections()] == ["Destino"]

def test_saving_a_new_map_from_the_question_asks_a_name_then_opens_the_collection(window, storage):
    target = seed(storage, "Destino", ("about:blank", "about:blank", "about:blank"))
    make_map(window, 2)
    window.open_map()
    open_row(window, target.id)
    window.choice_dialog.save_button.click()
    assert not window.choice_dialog.isVisible()
    assert window.name_dialog.isVisible()
    window.name_dialog.field.setText("Rascunho")
    window.name_dialog.confirm_button.click()
    assert sorted(c.name for c in storage.collections()) == ["Destino", "Rascunho"]
    assert window.map_tracker.origin.id == target.id
    assert len(urls_of(window)) == 3
    kept = collection_named(storage, "Rascunho")
    assert kept.page_count == 2

def test_cancelling_the_name_after_the_question_keeps_everything(window, storage):
    target = seed(storage, "Destino", ("about:blank", "about:blank", "about:blank"))
    make_map(window, 2)
    window.open_map()
    open_row(window, target.id)
    window.choice_dialog.save_button.click()
    window.name_dialog.cancel_button.click()
    assert not window.name_dialog.isVisible()
    assert len(urls_of(window)) == 2
    assert window.map_tracker.origin is None
    assert len(storage.collections()) == 1

def test_when_the_slots_are_full_the_question_turns_into_the_full_notice_and_nothing_changes(window, storage):
    for index in range(MAX_COLLECTIONS):
        seed(storage, f"Mapa {index}", ("about:blank", "about:blank", "about:blank"))
    target = collection_named(storage, "Mapa 0")
    make_map(window, 2)
    window.open_map()
    open_row(window, target.id)
    assert window.choice_dialog.state == ASK
    window.choice_dialog.save_button.click()
    assert window.choice_dialog.isVisible()
    assert window.choice_dialog.state == NOTICE
    assert window.choice_dialog.title.text() == tr("collections.full.title")
    window.choice_dialog.cancel_button.click()
    assert len(urls_of(window)) == 2
    assert window.map_tracker.origin is None
    assert len(storage.collections()) == MAX_COLLECTIONS

def test_a_modified_collection_asks_with_the_update_wording(window, storage):
    first = seed(storage, "Primeira")
    second = seed(storage, "Segunda", ("about:blank", "about:blank", "about:blank"))
    window.open_collection(first.id)
    window.manager.open_page("about:blank", activate=False)
    window.open_map()
    open_row(window, second.id)
    dialog = window.choice_dialog
    assert dialog.state == ASK
    assert "Primeira" in dialog.body.text() and "Segunda" in dialog.body.text()
    assert dialog.save_button.text() == tr("collections.save_changes")

def test_saving_changes_from_the_question_updates_the_origin_and_opens_the_other_one(window, storage):
    first = seed(storage, "Primeira")
    second = seed(storage, "Segunda", ("about:blank", "about:blank", "about:blank"))
    window.open_collection(first.id)
    window.manager.open_page("about:blank", activate=False)
    window.open_map()
    open_row(window, second.id)
    window.choice_dialog.save_button.click()
    assert not window.choice_dialog.isVisible()
    assert not window.name_dialog.isVisible()
    assert collection_named(storage, "Primeira").page_count == 3
    assert len(storage.collections()) == 2
    assert window.map_tracker.origin.id == second.id
    assert len(urls_of(window)) == 3

def test_discarding_changes_leaves_the_origin_as_it_was_saved(window, storage):
    first = seed(storage, "Primeira")
    second = seed(storage, "Segunda", ("about:blank", "about:blank", "about:blank"))
    window.open_collection(first.id)
    window.manager.open_page("about:blank", activate=False)
    window.open_map()
    open_row(window, second.id)
    window.choice_dialog.discard_button.click()
    assert collection_named(storage, "Primeira").page_count == 2
    assert window.map_tracker.origin.id == second.id

def test_a_failing_update_in_the_question_shows_a_notice_and_keeps_the_map(window, storage, monkeypatch):
    first = seed(storage, "Primeira")
    second = seed(storage, "Segunda", ("about:blank", "about:blank", "about:blank"))
    window.open_collection(first.id)
    window.manager.open_page("about:blank", activate=False)
    window.open_map()
    open_row(window, second.id)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("falha")

    monkeypatch.setattr(storage, "update_collection", broken)
    window.choice_dialog.save_button.click()
    assert window.choice_dialog.state == NOTICE
    assert window.choice_dialog.title.text() == tr("collections.failed.title")
    assert window.map_tracker.origin.id == first.id
    assert len(urls_of(window)) == 3

def test_the_origin_deleted_elsewhere_turns_save_changes_into_a_new_name(window, storage):
    first = seed(storage, "Primeira")
    second = seed(storage, "Segunda", ("about:blank", "about:blank", "about:blank"))
    window.open_collection(first.id)
    window.manager.open_page("about:blank", activate=False)
    window.open_map()
    open_row(window, second.id)
    storage.delete_collection(first.id)
    window.choice_dialog.save_button.click()
    assert window.name_dialog.isVisible()
    window.name_dialog.field.setText("Novo")
    window.name_dialog.confirm_button.click()
    assert window.map_tracker.origin.id == second.id
    assert sorted(c.name for c in storage.collections()) == ["Novo", "Segunda"]

def test_the_question_is_not_asked_when_the_origin_was_not_modified(window, storage):
    first = seed(storage, "Primeira")
    second = seed(storage, "Segunda", ("about:blank", "about:blank", "about:blank"))
    window.open_collection(first.id)
    window.manager.activate(window.manager.graph.nodes()[1].id)
    window.open_map()
    open_row(window, second.id)
    assert not window.choice_dialog.isVisible()
    assert window.map_tracker.origin.id == second.id

def test_closing_a_window_never_asks_anything(make_manager, storage):
    manager = make_manager(storage)
    window = manager.open_window()
    make_map(window, 3)
    window.open_map()
    window.close()
    QTest.qWait(100)
    assert storage.collections() == []

def test_renaming_from_the_panel_updates_the_list_and_returns_to_it(window, storage):
    item = seed(storage, "Antigo")
    window.open_collections()
    window.collections_panel.rename_requested.emit(item.id)
    assert window.name_dialog.isVisible()
    assert window.name_dialog.title.text() == tr("collections.rename.title")
    assert window.name_dialog.field.text() == "Antigo"
    window.name_dialog.field.setText("Novo")
    window.name_dialog.confirm_button.click()
    assert [c.name for c in storage.collections()] == ["Novo"]
    assert not window.name_dialog.isVisible()
    assert window.collections_panel.isVisible()
    assert [row.title for row in window.collections_panel.rows] == ["Novo"]

def test_renaming_to_its_own_name_with_other_case_is_allowed(window, storage):
    item = seed(storage, "antigo")
    window.open_collections()
    window.collections_panel.rename_requested.emit(item.id)
    window.name_dialog.field.setText("ANTIGO")
    assert window.name_dialog.confirm_button.isEnabled()
    window.name_dialog.confirm_button.click()
    assert [c.name for c in storage.collections()] == ["ANTIGO"]

def test_renaming_to_another_collections_name_is_blocked(window, storage):
    item = seed(storage, "Um")
    seed(storage, "Dois")
    window.open_collections()
    window.collections_panel.rename_requested.emit(item.id)
    window.name_dialog.field.setText("dois")
    assert not window.name_dialog.confirm_button.isEnabled()
    assert window.name_dialog.error.text() == tr("collections.error.taken")

def test_cancelling_a_rename_returns_to_the_panel(window, storage):
    item = seed(storage, "Um")
    window.open_collections()
    window.collections_panel.rename_requested.emit(item.id)
    window.name_dialog.cancel_button.click()
    assert not window.name_dialog.isVisible()
    assert window.collections_panel.isVisible()
    assert [c.name for c in storage.collections()] == ["Um"]

def test_escape_in_a_rename_also_returns_to_the_panel(window, storage):
    item = seed(storage, "Um")
    window.open_collections()
    window.collections_panel.rename_requested.emit(item.id)
    QTest.keyClick(window.name_dialog.field, Qt.Key.Key_Escape)
    assert window.collections_panel.isVisible()

def test_renaming_the_open_collection_updates_the_rail(window, storage):
    item = seed(storage, "Antigo")
    window.open_collection(item.id)
    window.open_map()
    window.open_collections()
    window.collections_panel.rename_requested.emit(item.id)
    window.name_dialog.field.setText("Novo")
    window.name_dialog.confirm_button.click()
    assert window.map_tracker.origin.name == "Novo"
    assert window.collections_menu.name_label.full_text == "Novo"

def test_renaming_a_collection_deleted_elsewhere_just_shows_the_panel(window, storage):
    item = seed(storage, "Um")
    window.open_collections()
    storage.delete_collection(item.id)
    window.collections_panel.rename_requested.emit(item.id)
    assert not window.name_dialog.isVisible()
    assert window.collections_panel.isVisible()
    assert window.collections_panel.rows == []

def test_deleting_a_collection_in_the_panel_updates_the_count_in_the_rail(window, storage):
    item = seed(storage, "Um")
    seed(storage, "Dois")
    window.open_map()
    window.open_collections()
    panel = window.collections_panel
    row = next(i for i, r in enumerate(panel.rows) if r.title == "Um")
    zone = panel.list.remove_zone(row)
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, zone.center())
    zone = panel.list.remove_zone(row)
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, zone.center())
    assert [c.name for c in storage.collections()] == ["Dois"]
    assert window.collections_menu.collections_button.text() == f"Coleções (1/{MAX_COLLECTIONS})"

def test_deleting_the_open_collection_leaves_the_map_as_an_unsaved_map_without_touching_it(window, storage):
    item = seed(storage, "Um", ("about:blank", "about:blank", "about:blank"))
    window.open_collection(item.id)
    window.open_map()
    window.open_collections()
    panel = window.collections_panel
    for _ in range(2):
        QTest.mouseClick(
            panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            panel.list.remove_zone(0).center(),
        )
    assert storage.collections() == []
    assert window.map_tracker.origin is None
    assert window.map_tracker.unsaved
    assert len(urls_of(window)) == 3
    assert window.collections_menu.name_label.full_text == tr("collections.unsaved_map")

def test_another_window_that_saved_a_collection_is_seen_when_the_map_opens(make_manager, storage):
    manager = make_manager(storage)
    first, second = manager.open_window(), manager.open_window()
    make_map(second, 2)
    save_current(second, "Da segunda")
    first.open_map()
    assert first.collections_menu.collections_button.text() == f"Coleções (1/{MAX_COLLECTIONS})"
    assert first.map_tracker.origin is None

def test_a_collection_deleted_from_another_window_clears_the_origin_when_the_map_opens(make_manager, storage):
    manager = make_manager(storage)
    first, second = manager.open_window(), manager.open_window()
    make_map(first, 2)
    save_current(first, "Mapa")
    first.close_map()
    second.open_collections()
    storage.delete_collection(first.map_tracker.origin.id)
    first.open_map()
    assert first.map_tracker.origin is None
    assert first.collections_menu.name_label.full_text == tr("collections.unsaved_map")

def test_clearing_browsing_data_keeps_the_collections(window, storage):
    seed(storage, "Fica")
    storage.add_visit("https://exemplo.org", "Exemplo")
    window.open_clear_data_dialog()
    window.clear_dialog.confirmed.emit()
    assert wait_until(lambda: storage.visits() == [])
    assert [c.name for c in storage.collections()] == ["Fica"]

def test_the_clear_dialog_says_collections_are_kept():
    assert "coleções" in tr("clear.body")

def test_a_restored_session_does_not_touch_the_collections(make_manager, tmp_path):
    db = tmp_path / "guild.db"
    store = Storage(db)
    seed(store, "Guardada")
    first = make_manager(store, restore_session=True)
    window = first.open_window()
    window.manager.open_page("about:blank", activate=False)
    QTest.qWait(300)
    window.close()
    QTest.qWait(100)
    make_manager.dispose(first)
    store.close()

    store = Storage(db)
    second = make_manager(store, restore_session=True)
    try:
        reopened = second.open_window()
        assert len(urls_of(reopened)) == 2
        assert reopened.map_tracker.origin is None
        assert [c.name for c in store.collections()] == ["Guardada"]
        reopened.open_map()
        assert reopened.collections_menu.collections_button.text() == f"Coleções (1/{MAX_COLLECTIONS})"
    finally:
        make_manager.dispose(second)
        store.close()

def test_opening_a_collection_in_the_main_window_becomes_the_session_that_is_restored(make_manager, tmp_path):
    db = tmp_path / "guild.db"
    store = Storage(db)
    target = seed(store, "Destino", ("about:blank", "about:blank", "about:blank"))
    first = make_manager(store, restore_session=True)
    window = first.open_window()
    window.open_collection(target.id)
    QTest.qWait(400)
    window.close()
    QTest.qWait(100)
    make_manager.dispose(first)
    store.close()

    store = Storage(db)
    second = make_manager(store, restore_session=True)
    try:
        reopened = second.open_window()
        assert len(urls_of(reopened)) == 3
        assert reopened.map_tracker.origin is None
    finally:
        make_manager.dispose(second)
        store.close()

def test_a_collection_never_opens_by_itself_at_startup(make_manager, tmp_path):
    db = tmp_path / "guild.db"
    store = Storage(db)
    seed(store, "Guardada", ("about:blank", "about:blank", "about:blank"))
    manager = make_manager(store, restore_session=True)
    try:
        window = manager.open_window()
        assert len(urls_of(window)) == 1
        assert window.map_tracker.origin is None
    finally:
        make_manager.dispose(manager)
        store.close()

def test_dialogs_and_the_panel_never_stack(window, storage):
    seed(storage, "Um")
    window.open_map()
    window.collections_menu.save_as_button.click()
    assert window.visible_dialog is window.name_dialog
    window.open_settings_dialog()
    assert window.visible_dialog is window.settings_dialog
    assert not window.name_dialog.isVisible()
    window.open_clear_data_dialog()
    assert window.visible_dialog is window.clear_dialog
    window.close_clear_dialog()
    window.collections_menu.save_as_button.click()
    assert window.visible_dialog is window.name_dialog

def test_the_rail_stays_below_the_scrim_so_it_is_covered_when_a_card_is_up(window):
    window.open_map()
    window.collections_menu.save_as_button.click()
    children = window._body.children()
    assert children.index(window.collections_menu) < children.index(window.panel_scrim)

def test_the_name_dialog_is_centered_in_the_content_area(window):
    window.open_map()
    window.collections_menu.save_as_button.click()
    dialog, area = window.name_dialog, window.content.geometry()
    assert abs(dialog.geometry().center().x() - area.center().x()) <= 1
    assert dialog.geometry().right() <= window.width()

def test_a_narrow_window_keeps_the_cards_inside_it(window):
    window.resize(480, 520)
    QTest.qWait(50)
    window.open_map()
    window.collections_menu.save_as_button.click()
    assert window.name_dialog.geometry().left() >= 0
    assert window.name_dialog.geometry().right() <= window.width()

def test_the_collections_panel_covers_what_is_behind_it(window):
    window.open_collections()
    panel = window.collections_panel
    assert panel.isVisible()
    assert panel.geometry().width() > 0

def test_keyboard_flow_save_with_enter(window, storage):
    make_map(window)
    window.open_map()
    window.collections_menu.save_as_button.click()
    window.name_dialog.field.setText("Pelo teclado")
    window.name_dialog.field.setFocus()
    QTest.keyClick(window.name_dialog.field, ENTER)
    assert [c.name for c in storage.collections()] == ["Pelo teclado"]

def test_cancelling_the_question_forgets_the_pending_collection_for_good(window, storage):
    target = seed(storage, "Destino", ("about:blank", "about:blank", "about:blank"))
    make_map(window, 2)
    window.open_map()
    open_row(window, target.id)
    window.choice_dialog.cancel_button.click()
    window.collections_menu.save_as_button.click()
    window.name_dialog.field.setText("Meu rascunho")
    window.name_dialog.confirm_button.click()
    assert window.map_tracker.origin.name == "Meu rascunho"
    assert len(urls_of(window)) == 2
    assert [c.name for c in storage.collections() if c.id == window.map_tracker.origin.id] == ["Meu rascunho"]

def test_dismissing_the_question_with_the_scrim_also_forgets_the_pending_collection(window, storage):
    target = seed(storage, "Destino", ("about:blank", "about:blank", "about:blank"))
    make_map(window, 2)
    window.open_map()
    open_row(window, target.id)
    window.panel_scrim.pressed.emit()
    window.collections_menu.save_as_button.click()
    window.name_dialog.field.setText("Outro")
    window.name_dialog.confirm_button.click()
    assert len(urls_of(window)) == 2

def test_cancelling_the_name_dialog_forgets_the_pending_collection_too(window, storage):
    target = seed(storage, "Destino", ("about:blank", "about:blank", "about:blank"))
    make_map(window, 2)
    window.open_map()
    open_row(window, target.id)
    window.choice_dialog.save_button.click()
    window.name_dialog.cancel_button.click()
    window.collections_menu.save_as_button.click()
    window.name_dialog.field.setText("Outro")
    window.name_dialog.confirm_button.click()
    assert len(urls_of(window)) == 2

def test_a_rename_target_deleted_before_confirming_closes_the_dialog_and_shows_the_panel(window, storage):
    item = seed(storage, "Um")
    window.open_collections()
    window.collections_panel.rename_requested.emit(item.id)
    storage.delete_collection(item.id)
    window.name_dialog.field.setText("Novo")
    window.name_dialog.confirm_button.click()
    assert not window.name_dialog.isVisible()
    assert window.collections_panel.isVisible()
    assert storage.collections() == []

def test_the_rail_goes_back_under_the_scrim_even_if_it_was_raised(window):
    window.open_map()
    window.collections_menu.raise_()
    window.collections_menu.save_as_button.click()
    window.collections_menu.raise_()
    window._sync_collections_menu()
    children = window._body.children()
    assert children.index(window.collections_menu) < children.index(window.panel_scrim)

def test_opening_a_collection_ends_a_full_screen_a_site_asked_for(window, storage):
    window.open_map()
    target = seed(storage, "Destino")
    calls = []
    window._end_site_fullscreen = lambda: calls.append(1)
    window.open_collection(target.id)
    assert calls == [1]
