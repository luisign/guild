import time
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QSignalSpy, QTest
from shiboken6 import delete as delete_qobject

from guild.core.logins import UnavailableVault, Vault
from guild.core.settings import Settings
from guild.core.storage import NullStorage, Storage
from guild.core.vault_worker import VaultWorker
from guild.i18n import tr
from guild.ui import theme
from guild.ui.browser_profile import create_private_profile
from guild.ui.main_window import MainWindow
from tests.helpers import serve_directory, show_and_settle, wait_until

NOW = int(time.time())

class Backend:
    def __init__(self):
        self.data = {}

    def set_password(self, service, username, password):
        self.data[(service, username)] = password

    def get_password(self, service, username):
        return self.data.get((service, username))

    def delete_password(self, service, username):
        del self.data[(service, username)]

@pytest.fixture
def storage():
    store = Storage(":memory:")
    yield store
    store.close()

@pytest.fixture
def settings(app):
    store = Settings()
    yield store
    store.deleteLater()

@pytest.fixture
def backend():
    return Backend()

@pytest.fixture
def make_window(app, settings, storage, backend):
    made = []

    def build(private=False, store=None, seed=True, vault="working", **kwargs):
        target = store if store is not None else storage
        if seed and not private:
            for origin, username in (("https://exemplo.com", "alice"), ("https://github.com", "bob")):
                target.add_login(origin, username, when=NOW)
                backend.data[(f"Guild {origin}", username)] = f"segredo-{username}"
        if vault == "working":
            worker = VaultWorker(Vault(backend), threaded=False)
        else:
            worker = VaultWorker(UnavailableVault(), threaded=False)
        profile = create_private_profile() if private else None
        window = MainWindow(profile=profile, private=private, storage=target, settings=settings, vault=worker, **kwargs)
        made.append((window, profile))
        show_and_settle(window)
        return window

    yield build
    for window, profile in made:
        window.close()
        delete_qobject(window)
        QTest.qWait(150)
        if profile is not None:
            delete_qobject(profile)

def click_remove(panel, row):
    zone = panel.list.remove_zone(row)
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, zone.center())

def test_the_settings_button_opens_the_saved_passwords_panel(make_window):
    window = make_window()
    window.open_settings_dialog()
    assert window.settings_dialog.logins_button.isEnabled()
    window.settings_dialog.logins_button.click()
    assert window.logins_panel.isVisible()
    assert window.visible_panel is window.logins_panel
    assert not window.settings_dialog.isVisible()
    assert window.panel_scrim.isVisible()
    assert [row.title for row in window.logins_panel.rows] == ["exemplo.com", "github.com"]

def test_the_panel_lists_what_the_window_storage_holds(make_window, storage):
    window = make_window()
    window.open_logins()
    assert [(row.title, row.subtitle) for row in window.logins_panel.rows] == [
        ("exemplo.com", "alice"),
        ("github.com", "bob"),
    ]

def test_opening_the_panel_closes_the_other_panels_and_dialogs(make_window):
    window = make_window()
    window.open_history()
    window.open_logins()
    assert not window.history_panel.isVisible()
    assert window.logins_panel.isVisible()
    window.open_bookmarks()
    assert not window.logins_panel.isVisible()
    assert window.bookmarks_panel.isVisible()
    window.open_logins()
    window.open_settings_dialog()
    assert not window.logins_panel.isVisible()
    assert window.settings_dialog.isVisible()

def test_closing_the_panel_hides_the_scrim_and_forgets_the_confirmation(make_window):
    window = make_window()
    window.open_logins()
    click_remove(window.logins_panel, 0)
    assert window.logins_panel.confirming_key is not None
    window.dismiss_panels()
    assert not window.logins_panel.isVisible()
    assert not window.panel_scrim.isVisible()
    assert window.logins_panel.confirming_key is None

def test_escape_in_the_search_field_closes_the_panel(make_window):
    window = make_window()
    window.open_logins()
    QTest.keyClick(window.logins_panel.search, Qt.Key.Key_Escape)
    assert wait_until(lambda: not window.logins_panel.isVisible())
    assert not window.panel_scrim.isVisible()

def test_clicking_the_scrim_closes_the_panel(make_window):
    window = make_window()
    window.open_logins()
    QTest.mouseClick(window.panel_scrim, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(8, 8))
    assert wait_until(lambda: not window.logins_panel.isVisible())

def test_the_panel_sits_at_the_right_edge_of_the_content_area(make_window):
    window = make_window()
    window.resize(1000, 640)
    QTest.qWait(100)
    window.open_logins()
    area = window.content.geometry()
    panel = window.logins_panel
    assert panel.geometry().right() <= area.right()
    assert panel.geometry().right() >= area.right() - 4
    assert panel.height() <= area.height() + 2
    window.resize(560, 420)
    QTest.qWait(150)
    assert panel.geometry().right() <= window.content.geometry().right()
    assert panel.width() <= window.content.geometry().width()

def test_removing_a_login_in_the_window_clears_the_keyring_and_the_database(make_window, storage, backend):
    window = make_window()
    window.open_logins()
    panel = window.logins_panel
    spy = QSignalSpy(panel.removed)
    click_remove(panel, 0)
    click_remove(panel, 0)
    assert wait_until(lambda: spy.count() == 1)
    assert [(login.origin, login.username) for login in storage.logins()] == [("https://github.com", "bob")]
    assert list(backend.data) == [("Guild https://github.com", "bob")]

def test_removing_all_in_the_window_leaves_nothing_saved(make_window, storage, backend):
    window = make_window()
    window.open_logins()
    panel = window.logins_panel
    panel.clear_button.click()
    panel.clear_button.click()
    assert wait_until(lambda: storage.logins() == [])
    assert backend.data == {}
    assert storage.login("https://exemplo.com", "alice") is None

def test_opening_a_row_navigates_this_page_to_the_login_origin(make_window, storage, backend, tmp_path):
    (tmp_path / "index.html").write_text("<title>Entrar</title><p>oi</p>", encoding="utf-8")
    server, port = serve_directory(tmp_path)
    try:
        origin = f"http://localhost:{port}"
        storage.add_login(origin, "dev", when=NOW)
        backend.data[(f"Guild {origin}", "dev")] = "segredo"
        window = make_window(seed=False)
        window.open_logins()
        panel = window.logins_panel
        assert [row.url for row in panel.rows] == [origin]
        center = panel.list.visualItemRect(panel.list.item(0)).center()
        QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
        assert wait_until(lambda: window.page.title() == "Entrar")
        assert not panel.isVisible()
    finally:
        server.shutdown()

def test_a_private_window_cannot_open_the_panel(make_window, storage):
    window = make_window(private=True, store=storage)
    window.open_settings_dialog()
    assert not window.settings_dialog.logins_button.isEnabled()
    assert window.settings_dialog.logins_button.toolTip() == tr("settings.privacy.clear_private_tip")
    window.open_logins()
    assert not window.logins_panel.isVisible()
    assert window.visible_panel is None

def test_a_window_without_persistent_storage_cannot_open_the_panel(make_window):
    window = make_window(store=NullStorage(), seed=False)
    window.open_settings_dialog()
    assert not window.settings_dialog.logins_button.isEnabled()
    assert window.settings_dialog.logins_button.toolTip() == tr("panel.unavailable")
    window.open_logins()
    assert not window.logins_panel.isVisible()

def test_without_a_keyring_the_panel_opens_but_removes_nothing(make_window, storage):
    window = make_window(vault="unavailable")
    window.open_logins()
    panel = window.logins_panel
    assert len(panel.rows) == 2
    assert panel.note.isVisible()
    assert not panel.clear_button.isEnabled()
    click_remove(panel, 0)
    click_remove(panel, 0)
    assert len(storage.logins()) == 2

def test_clearing_browsing_data_keeps_the_saved_passwords(make_window, storage, backend):
    window = make_window()
    window.open_clear_data_dialog()
    assert window.clear_dialog.isVisible()
    assert len(storage.logins()) == 2
    assert len(backend.data) == 2

def test_the_database_never_holds_a_password(make_window, storage, backend):
    window = make_window()
    window.open_logins()
    dump = "\n".join(storage._conn.iterdump())
    assert "segredo" not in dump

@pytest.mark.parametrize("mode", ["light", "dark"])
def test_the_panel_draws_in_both_themes_with_a_failure_note(make_window, backend, mode):
    theme.apply(mode)
    window = make_window()
    window.open_logins()
    panel = window.logins_panel
    panel._failure = tr("logins.failed_one")
    panel._sync_note()
    assert panel.note.isVisible()
    image = panel.grab().toImage()
    assert not image.isNull()
    assert image.width() == panel.width()
