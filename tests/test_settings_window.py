import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from shiboken6 import delete as delete_qobject
from guild.core.session import SessionPage, SessionSnapshot
from guild.core.settings import STARTUP_BLANK, STARTUP_RESTORE, Settings
from guild.core.storage import Storage
from guild.ui.browser_profile import create_private_profile
from guild.ui.main_window import MainWindow
from guild.ui.settings_dialog import MAX_WIDTH, MIN_BODY_HEIGHT
from guild.ui.window_manager import WindowManager
from guild.utils.constants import SEARCH_ENGINES
from tests.helpers import make_page, show_and_settle, wait_until
from tests.test_permissions import FakePermission

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier

@pytest.fixture
def site(tmp_path):
    return make_page(tmp_path, "a.html", "A")

@pytest.fixture
def storage():
    db = Storage()
    yield db
    db.close()

@pytest.fixture
def settings(app):
    store = Settings()
    yield store
    store.deleteLater()

@pytest.fixture
def make_window(app, settings, storage):
    made = []

    def make(url, private=False, shared=None, **options):
        profile = create_private_profile()
        window = MainWindow(
            start_url=url,
            profile=profile,
            storage=storage,
            private=private,
            settings=shared or settings,
            **options,
        )
        made.append((window, profile))
        show_and_settle(window)
        wait_until(lambda: window.page.title() == "A")
        return window

    yield make
    for window, profile in made:
        window.close()
        delete_qobject(window)
        QTest.qWait(150)
        delete_qobject(profile)
    QTest.qWait(100)

def capture_loads(window):
    urls = []
    window.view.load = lambda url: urls.append(url.toString())
    return urls

def page_has_focus(window):
    proxy = window.view.focusProxy()
    return window.view.hasFocus() or (proxy is not None and proxy.hasFocus())

def menu_entry(window):
    return next(action for action in window.menu_button.menu().actions() if action.text().startswith("Configurações"))

def test_ctrl_comma_opens_the_settings(make_window, site):
    window = make_window(site)
    assert not window.settings_dialog.isVisible()
    QTest.keyClick(window.view, Qt.Key.Key_Comma, CTRL)
    assert wait_until(lambda: window.settings_dialog.isVisible())
    assert window.panel_scrim.isVisible()

def test_plain_comma_and_other_combinations_do_not_open_it(make_window, site):
    window = make_window(site)
    QTest.keyClick(window.view, Qt.Key.Key_Comma)
    QTest.keyClick(window.view, Qt.Key.Key_Comma, SHIFT)
    QTest.keyClick(window.view, Qt.Key.Key_Comma, CTRL | SHIFT)
    QTest.qWait(300)
    assert not window.settings_dialog.isVisible()

def test_the_menu_entry_is_active_and_opens_the_settings(make_window, site):
    window = make_window(site)
    entry = menu_entry(window)
    assert entry.text() == "Configurações\tCtrl+,"
    assert entry.isEnabled()
    entry.trigger()
    assert wait_until(lambda: window.settings_dialog.isVisible())

def test_a_private_window_opens_the_settings_but_cannot_clear_data(make_window, site):
    window = make_window(site, private=True)
    assert menu_entry(window).isEnabled()
    QTest.keyClick(window.view, Qt.Key.Key_Comma, CTRL)
    assert wait_until(lambda: window.settings_dialog.isVisible())
    assert not window.settings_dialog.clear_button.isEnabled()
    window.settings_dialog.clear_button.click()
    QTest.qWait(200)
    assert not window.clear_dialog.isVisible()
    assert window.settings_dialog.isVisible()

def test_opening_it_twice_keeps_it_as_it_is(make_window, site):
    window = make_window(site)
    window.open_settings_dialog()
    window.settings_dialog.search_row.buttons["Bing"].click()
    window.open_settings_dialog()
    assert window.settings_dialog.isVisible()
    assert window.settings_dialog.search_row.current == "Bing"

def test_the_close_button_closes_it_and_the_scrim(make_window, site):
    window = make_window(site)
    window.open_settings_dialog()
    window.settings_dialog.close_button.click()
    assert not window.settings_dialog.isVisible()
    assert not window.panel_scrim.isVisible()

def test_escape_closes_it(make_window, site):
    window = make_window(site)
    window.open_settings_dialog()
    QTest.keyClick(window.settings_dialog, Qt.Key.Key_Escape)
    assert not window.settings_dialog.isVisible()
    assert not window.panel_scrim.isVisible()

def test_clicking_outside_closes_it(make_window, site):
    window = make_window(site)
    window.open_settings_dialog()
    QTest.mouseClick(window.panel_scrim, Qt.MouseButton.LeftButton, pos=QPoint(5, window.panel_scrim.height() - 5))
    assert not window.settings_dialog.isVisible()
    assert not window.panel_scrim.isVisible()

def test_clicking_inside_does_not_close_it(make_window, site):
    window = make_window(site)
    window.open_settings_dialog()
    QTest.mouseClick(window.settings_dialog.title, Qt.MouseButton.LeftButton)
    assert window.settings_dialog.isVisible()

def test_the_safe_choice_has_the_focus_when_it_opens(make_window, site):
    window = make_window(site)
    window.open_settings_dialog()
    assert wait_until(lambda: window.settings_dialog.close_button.hasFocus())

def test_the_page_gets_the_focus_back_when_it_closes(make_window, site):
    window = make_window(site)
    window.address.setFocus()
    assert wait_until(lambda: window.address.hasFocus())
    window.open_settings_dialog()
    window.address.setFocus()
    assert wait_until(lambda: window.address.hasFocus())
    window.settings_dialog.close_button.click()
    assert wait_until(lambda: page_has_focus(window))

def test_closing_when_it_is_not_open_leaves_the_focus_alone(make_window, site):
    window = make_window(site)
    window.address.setFocus()
    assert wait_until(lambda: window.address.hasFocus())
    window.close_settings_dialog()
    assert window.address.hasFocus()

def test_it_works_in_the_map_and_stays_there(make_window, site):
    window = make_window(site)
    window.open_map()
    focus_calls = []
    window.view.setFocus = lambda *arguments: focus_calls.append(arguments)
    window.open_settings_dialog()
    assert window.settings_dialog.isVisible()
    window.settings_dialog.close_button.click()
    assert not window.settings_dialog.isVisible()
    assert window.in_map_mode
    assert not page_has_focus(window)
    assert focus_calls == []

def test_outside_the_map_closing_gives_the_focus_to_the_page(make_window, site):
    window = make_window(site)
    focus_calls = []
    window.view.setFocus = lambda *arguments: focus_calls.append(arguments)
    window.open_settings_dialog()
    window.settings_dialog.close_button.click()
    assert len(focus_calls) == 1

def test_asking_again_while_it_is_open_does_not_move_the_focus(make_window, site):
    window = make_window(site)
    window.open_settings_dialog()
    window.settings_dialog.folder_button.setFocus()
    assert window.settings_dialog.focusWidget() is window.settings_dialog.folder_button
    window.open_settings_dialog()
    assert window.settings_dialog.focusWidget() is window.settings_dialog.folder_button

def test_even_the_narrowest_window_has_room_for_the_whole_width(make_window, site):
    window = make_window(site)
    window.resize(1, 700)
    QTest.qWait(300)
    window.open_settings_dialog()
    dialog = window.settings_dialog
    area = window.content.geometry()
    assert area.width() - 24 >= MAX_WIDTH
    assert dialog.width() == MAX_WIDTH
    assert window._body.rect().contains(dialog.geometry())

def test_the_dialog_fills_a_short_window_down_to_a_small_margin(make_window, site):
    window = make_window(site)
    window.resize(900, 400)
    QTest.qWait(300)
    window.open_settings_dialog()
    dialog = window.settings_dialog
    area = window.content.geometry()
    assert dialog.height() == area.height() - 32 + dialog._pad * 2
    assert dialog.geometry().top() + dialog._pad == area.top() + 24

def test_the_dialog_is_centered_under_the_bar_and_inside_the_window(make_window, site):
    window = make_window(site)
    window.resize(1200, 800)
    QTest.qWait(200)
    window.open_settings_dialog()
    dialog = window.settings_dialog
    area = window.content.geometry()
    assert dialog.width() == MAX_WIDTH
    assert abs(dialog.geometry().center().x() - area.center().x()) <= 1
    assert abs(dialog.geometry().top() + dialog._pad - (area.top() + 24)) <= 1
    assert window._body.rect().contains(dialog.geometry())
    assert dialog.parent() is window._body

def test_the_dialog_covers_the_page_and_the_scrim_covers_the_window(make_window, site):
    window = make_window(site)
    window.open_settings_dialog()
    children = window._body.children()
    assert children.index(window.settings_dialog) > children.index(window.panel_scrim) > children.index(window.content)
    assert window.panel_scrim.geometry() == window._body.rect()

@pytest.mark.parametrize("size", [(1200, 800), (700, 600), (520, 420), (505, 300), (505, 162)])
def test_the_dialog_stays_inside_the_window_at_any_size(make_window, site, size):
    window = make_window(site)
    window.open_settings_dialog()
    window.resize(*size)
    QTest.qWait(300)
    dialog = window.settings_dialog
    assert window.panel_scrim.geometry() == window._body.rect()
    children = window._body.children()
    assert children.index(dialog) > children.index(window.panel_scrim)
    if dialog.scroll.height() > MIN_BODY_HEIGHT:
        assert window._body.rect().contains(dialog.geometry())
    assert dialog.close_button.isVisible()

def test_a_window_300_px_high_fits_the_card_without_touching_the_minimum(make_window, site):
    window = make_window(site)
    window.resize(505, 300)
    QTest.qWait(300)
    window.open_settings_dialog()
    dialog = window.settings_dialog
    assert dialog.scroll.height() - MIN_BODY_HEIGHT >= 12
    assert window._body.rect().contains(dialog.geometry())

def test_a_short_window_makes_the_body_scroll_instead_of_clipping(make_window, site):
    window = make_window(site)
    window.resize(900, 400)
    QTest.qWait(300)
    window.open_settings_dialog()
    dialog = window.settings_dialog
    assert window._body.rect().contains(dialog.geometry())
    assert dialog.scroll.height() < dialog.body.sizeHint().height()
    window.resize(900, 900)
    QTest.qWait(300)
    assert dialog.scroll.height() == dialog.body.sizeHint().height()
    assert window._body.rect().contains(dialog.geometry())

def test_opening_it_closes_a_panel_and_the_find_bar(make_window, site):
    window = make_window(site)
    window.open_find_bar()
    window.open_history()
    window.open_settings_dialog()
    assert not window.history_panel.isVisible()
    assert not window.find_bar.isVisible()
    assert window.settings_dialog.isVisible()
    assert window.panel_scrim.isVisible()

def test_opening_a_panel_closes_the_settings_and_keeps_the_scrim(make_window, site):
    window = make_window(site)
    window.open_settings_dialog()
    window.open_history()
    assert not window.settings_dialog.isVisible()
    assert window.history_panel.isVisible()
    assert window.panel_scrim.isVisible()
    window.dismiss_panels()
    assert not window.panel_scrim.isVisible()

def test_closing_a_panel_does_not_remove_the_scrim_under_the_dialog(make_window, site):
    window = make_window(site)
    window.open_history()
    window.open_settings_dialog()
    window._on_panel_closed()
    assert window.panel_scrim.isVisible()

def test_the_clear_data_button_swaps_the_settings_for_the_confirmation(make_window, site):
    window = make_window(site)
    window.open_settings_dialog()
    window.settings_dialog.clear_button.click()
    assert wait_until(lambda: window.clear_dialog.isVisible())
    assert not window.settings_dialog.isVisible()
    assert window.panel_scrim.isVisible()
    window.clear_dialog.cancel_button.click()
    assert not window.panel_scrim.isVisible()
    assert wait_until(lambda: page_has_focus(window))

def test_clearing_from_the_settings_really_clears(make_window, site, storage):
    storage.add_visit("https://example.com/", "Exemplo")
    window = make_window(site)
    assert storage.visits()
    window.open_settings_dialog()
    window.settings_dialog.clear_button.click()
    window.clear_dialog.confirm_button.click()
    assert not storage.visits()

def test_the_clear_data_shortcut_replaces_the_settings(make_window, site):
    window = make_window(site)
    window.open_settings_dialog()
    window.open_clear_data_dialog()
    assert window.clear_dialog.isVisible()
    assert not window.settings_dialog.isVisible()
    assert window.visible_dialog is window.clear_dialog
    window.clear_dialog.cancel_button.click()
    assert window.visible_dialog is None
    assert not window.panel_scrim.isVisible()

def test_the_settings_replace_the_clear_data_dialog(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    window.open_settings_dialog()
    assert window.settings_dialog.isVisible()
    assert not window.clear_dialog.isVisible()
    assert window.visible_dialog is window.settings_dialog
    assert window.panel_scrim.isVisible()

def test_clicking_outside_closes_only_the_dialog_that_is_open(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    window._on_scrim_pressed()
    assert not window.clear_dialog.isVisible()
    window.open_settings_dialog()
    window._on_scrim_pressed()
    assert not window.settings_dialog.isVisible()
    window.open_history()
    window._on_scrim_pressed()
    assert not window.history_panel.isVisible()

def test_the_permission_popover_waits_while_the_settings_are_open(make_window, site):
    window = make_window(site)
    window.manager.permissions.add(window.manager.current_id, FakePermission())
    assert window.permission_popover.isVisible()
    window.open_settings_dialog()
    assert not window.permission_popover.isVisible()
    window.settings_dialog.close_button.click()
    assert window.permission_popover.isVisible()

def test_the_dialog_in_one_window_does_not_open_in_another(make_window, site):
    first = make_window(site)
    second = make_window(site)
    first.open_settings_dialog()
    assert first.settings_dialog.isVisible()
    assert not second.settings_dialog.isVisible()

def test_choosing_a_search_engine_changes_the_next_search_in_every_window(make_window, site, settings):
    first = make_window(site)
    second = make_window(site)
    first.open_settings_dialog()
    first.settings_dialog.search_row.buttons["Bing"].click()
    first.settings_dialog.close_button.click()
    for window in (first, second):
        urls = capture_loads(window)
        window.navigate("gatos fofos")
        assert len(urls) == 1
        assert urls[0].startswith("https://www.bing.com/search?q=gatos")

def test_each_engine_builds_its_own_search_address(make_window, site, settings):
    window = make_window(site)
    urls = capture_loads(window)
    for name, template in SEARCH_ENGINES.items():
        settings.set_search_engine(name)
        window.navigate("a b")
        assert urls[-1].startswith(template.split("{")[0])
    assert len(urls) == len(SEARCH_ENGINES)
    assert len(set(urls)) == len(SEARCH_ENGINES)

def test_an_address_is_not_turned_into_a_search(make_window, site, settings):
    settings.set_search_engine("Google")
    window = make_window(site)
    urls = capture_loads(window)
    window.navigate("https://example.org/pagina")
    assert urls == ["https://example.org/pagina"]

def test_a_search_template_given_to_the_window_wins_over_the_preference(make_window, site, settings):
    settings.set_search_engine("Google")
    window = make_window(site, search_template="https://busca.example/?q={query}")
    urls = capture_loads(window)
    window.navigate("abc")
    assert urls == ["https://busca.example/?q=abc"]

def test_the_dialog_in_a_second_window_follows_a_change_made_in_the_first(make_window, site):
    first = make_window(site)
    second = make_window(site)
    second.open_settings_dialog()
    first.open_settings_dialog()
    first.settings_dialog.startup_row.buttons[STARTUP_BLANK].click()
    assert second.settings_dialog.startup_row.current == STARTUP_BLANK

def test_a_window_without_settings_gets_private_defaults(app, site):
    first, second = MainWindow(start_url=site), MainWindow(start_url=site)
    try:
        first.settings.set_search_engine("Bing")
        assert second.settings.search_engine == "DuckDuckGo"
        assert first.settings_dialog.search_row.current == "Bing"
    finally:
        for window in (first, second):
            window.close()
            delete_qobject(window)

def test_the_download_folder_comes_from_the_preferences(make_window, site, settings, tmp_path):
    window = make_window(site)
    assert window._download_folder() == settings.download_folder()
    settings.set_download_folder(tmp_path / "Escolhida")
    assert window._download_folder() == tmp_path / "Escolhida"
    settings.set_download_folder(None)
    assert window._download_folder() == settings.download_folder()

def test_a_folder_given_to_the_window_wins_over_the_preference(make_window, site, settings, tmp_path):
    settings.set_download_folder(tmp_path / "Escolhida")
    window = make_window(site, download_folder=lambda: tmp_path / "Injetada")
    assert window._download_folder() == tmp_path / "Injetada"

@pytest.fixture
def pages(tmp_path):
    return {name: make_page(tmp_path, f"{name}.html", f"Pagina {name.upper()}") for name in "ab"}

@pytest.fixture
def launch(app, tmp_path):
    created = []

    def start(settings=None, **options):
        store = Storage(tmp_path / "dados" / "guild.db")
        manager = WindowManager(storage=store, save_delay_ms=60, settings=settings, **options)
        created.append((manager, store))
        return manager

    yield start
    for manager, store in created:
        for window in manager.windows:
            window.close()
        QTest.qWait(100)
        store.close()

def seed_session(tmp_path, pages):
    store = Storage(tmp_path / "dados" / "guild.db")
    store.save_session(
        SessionSnapshot(
            (
                SessionPage(1, None, pages["a"], "Pagina A", 0.0, 0.0, 1),
                SessionPage(2, 1, pages["b"], "Pagina B", 10.0, 10.0, 2),
            ),
            2,
        )
    )
    store.close()

def test_the_window_manager_shares_one_settings_object_with_every_window(launch, settings, pages):
    manager = launch(settings=settings)
    normal = manager.open_window(pages["a"])
    private = manager.open_private_window(pages["a"])
    assert manager.settings is settings
    assert normal.settings is settings
    assert private.settings is settings

def test_the_window_manager_makes_its_own_settings_when_none_is_given(launch, pages):
    manager = launch()
    window = manager.open_window(pages["a"])
    assert isinstance(manager.settings, Settings)
    assert not manager.settings.persistent
    assert window.settings is manager.settings

def test_by_default_the_last_session_is_restored(launch, pages, tmp_path):
    seed_session(tmp_path, pages)
    window = launch().open_window()
    assert len(window.manager.graph.nodes()) == 2
    assert window.manager.graph.active_id == 2

def test_the_blank_page_preference_opens_a_blank_page_instead(launch, settings, pages, tmp_path):
    seed_session(tmp_path, pages)
    settings.set_startup(STARTUP_BLANK)
    window = launch(settings=settings).open_window()
    nodes = window.manager.graph.nodes()
    assert len(nodes) == 1
    assert nodes[0].url in ("", "about:blank")

def test_switching_back_to_restoring_brings_the_session_back(launch, settings, pages, tmp_path):
    seed_session(tmp_path, pages)
    settings.set_startup(STARTUP_BLANK)
    settings.set_startup(STARTUP_RESTORE)
    window = launch(settings=settings).open_window()
    assert len(window.manager.graph.nodes()) == 2

def test_the_preference_is_read_when_the_first_window_opens(launch, settings, pages, tmp_path):
    seed_session(tmp_path, pages)
    manager = launch(settings=settings)
    settings.set_startup(STARTUP_BLANK)
    window = manager.open_window()
    assert len(window.manager.graph.nodes()) == 1

def test_an_explicit_restore_choice_wins_over_the_preference(launch, settings, pages, tmp_path):
    seed_session(tmp_path, pages)
    settings.set_startup(STARTUP_BLANK)
    window = launch(settings=settings, restore_session=True).open_window()
    assert len(window.manager.graph.nodes()) == 2
    other = launch(settings=Settings(), restore_session=False).open_window()
    assert len(other.manager.graph.nodes()) == 1

def test_the_blank_start_replaces_the_saved_session_with_the_new_one(launch, settings, pages, tmp_path):
    seed_session(tmp_path, pages)
    settings.set_startup(STARTUP_BLANK)
    manager = launch(settings=settings)
    window = manager.open_window()
    QTest.qWait(300)
    window.close()
    QTest.qWait(100)
    store = Storage(tmp_path / "dados" / "guild.db")
    try:
        assert len(store.load_session().pages) == 1
    finally:
        store.close()

def test_an_address_given_at_launch_still_opens_after_the_restored_session(launch, pages, tmp_path):
    seed_session(tmp_path, pages)
    window = launch().open_window(pages["b"])
    assert len(window.manager.graph.nodes()) == 3
