import os
import subprocess
import sys
from pathlib import Path
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy, QTest
from shiboken6 import delete as delete_qobject
from guild import i18n
from guild.core import login_controller
from guild.core.data_cleaner import DataCleaner
from guild.core.login_controller import FAILED, SAVE, UNAVAILABLE, UPDATE, Offer
from guild.core.logins import UnavailableVault, Vault
from guild.core.storage import Storage
from guild.core.vault_worker import VaultWorker
from guild.ui import theme
from guild.ui.browser_profile import create_private_profile
from guild.ui.login_card import MAX_WIDTH, MIN_WIDTH, LoginCard
from guild.ui.main_window import MainWindow
from guild.ui.window_manager import WindowManager
from tests.helpers import show_and_settle, wait_until
from tests.test_data_cleaner import FakeProfile
from tests.test_login_flow import PAGES, Backend, Env, log_in, open_page, server_for, wait_for_offer
from tests.test_permissions import FakePermission

ROOT = Path(__file__).resolve().parent.parent

def offer(kind=SAVE, origin="https://example.com", username="alice"):
    return Offer(kind, origin, username, "s3cret" if kind in (SAVE, UPDATE) else "")

@pytest.fixture
def card(app):
    widget = LoginCard()
    widget.show()
    yield widget
    widget.close()

def test_the_card_starts_hidden_and_is_styled_like_the_other_popovers(app):
    widget = LoginCard()
    assert widget.isHidden() and widget.objectName() == "LoginCard"
    sheet = theme.stylesheet()
    for fragment in (
        "QFrame#LoginCard QLabel#PermissionMessage",
        "QFrame#LoginCard QPushButton,",
        "QFrame#LoginCard QPushButton:hover",
        "QFrame#LoginCard QPushButton:pressed",
        "QFrame#LoginCard QPushButton#PermissionAllow,",
        "QFrame#LoginCard QPushButton#PermissionAllow:hover",
        "QFrame#LoginCard QPushButton#PermissionAllow:pressed",
    ):
        assert fragment in sheet

def test_saving_names_the_user_and_the_site_without_the_scheme(card):
    card.show_offer(offer(SAVE, "https://example.com:8443", "alice"))
    assert card.message.text() == "Salvar a senha de <b>alice</b> em <b>example.com:8443</b>?"
    assert card.accept_button.text() == "Salvar"
    assert card.decline_button.text() == "Agora não"
    assert card.decline_button.isVisible()

def test_updating_asks_to_update(card):
    card.show_offer(offer(UPDATE, "http://localhost:8000", "bob"))
    assert card.message.text() == "Atualizar a senha de <b>bob</b> em <b>localhost:8000</b>?"
    assert card.accept_button.text() == "Atualizar"
    assert card.decline_button.isVisible()

def test_a_failure_has_a_single_button(card):
    card.show_offer(offer(FAILED))
    assert card.message.text() == "Não foi possível salvar a senha de <b>alice</b> em <b>example.com</b>."
    assert card.accept_button.text() == "Entendi"
    assert not card.decline_button.isVisible()

def test_a_missing_keyring_is_explained_with_a_single_button(card):
    card.show_offer(offer(UNAVAILABLE, username=""))
    assert card.message.text() == "Não dá para salvar senhas: o chaveiro do sistema não está disponível."
    assert card.accept_button.text() == "Entendi"
    assert not card.decline_button.isVisible()

def test_the_buttons_come_back_when_a_save_follows_a_notice(card):
    card.show_offer(offer(FAILED))
    card.show_offer(offer(SAVE))
    assert card.decline_button.isVisible() and card.accept_button.text() == "Salvar"

@pytest.mark.parametrize("language, save, update, ok", [
    ("en", "Save the password for <b>alice</b> on <b>example.com</b>?", "Update", "Got it"),
    ("es", "¿Guardar la contraseña de <b>alice</b> en <b>example.com</b>?", "Actualizar", "Entendido"),
])
def test_the_card_speaks_the_chosen_language(card, language, save, update, ok):
    i18n.set_language(language)
    card.show_offer(offer(SAVE))
    assert card.message.text() == save
    card.show_offer(offer(UPDATE))
    assert card.accept_button.text() == update
    card.show_offer(offer(FAILED))
    assert card.accept_button.text() == ok

def test_text_from_the_page_cannot_inject_markup_into_the_card(card):
    card.show_offer(offer(SAVE, "https://example.com", '<img src="http://evil.example/x.png"> & <b>x</b>'))
    text = card.message.text()
    assert "&lt;img src=" in text and "&amp;" in text and "&lt;b&gt;x&lt;/b&gt;" in text
    assert "<img" not in text
    assert text.count("<b>") == 2

def test_a_site_name_cannot_inject_markup_into_the_card(card):
    card.show_offer(offer(SAVE, "https://a<b>x</b>.example", "alice"))
    text = card.message.text()
    assert "a&lt;b&gt;x&lt;/b&gt;.example" in text
    assert text.count("<b>") == 2

def test_the_buttons_and_escape_send_the_right_signal(card):
    accepted, declined = QSignalSpy(card.accepted), QSignalSpy(card.declined)
    card.show_offer(offer())
    card.accept_button.click()
    assert (accepted.count(), declined.count()) == (1, 0)
    card.decline_button.click()
    card.close_button.click()
    assert (accepted.count(), declined.count()) == (1, 2)
    card.setFocus()
    QTest.keyClick(card, Qt.Key.Key_Escape)
    assert declined.count() == 3

def test_other_keys_do_not_decline(card):
    declined = QSignalSpy(card.declined)
    card.show_offer(offer())
    QTest.keyClick(card, Qt.Key.Key_A)
    assert declined.count() == 0

def test_the_card_width_stays_between_the_limits_and_the_height_follows_the_text(card):
    card.show_offer(offer(SAVE, "https://a-rather-long-site-name.example.com", "a-fairly-long-user-name@example.com"))
    card.fit_to(2000)
    assert card.width() == MAX_WIDTH
    wide_height = card.height()
    card.fit_to(10)
    assert card.width() == MIN_WIDTH
    assert card.height() > wide_height
    card.fit_to(300)
    assert card.width() == 300
    card.show_offer(offer(FAILED, "https://x.io", "a"))
    card.fit_to(MAX_WIDTH)
    short = card.height()
    card.show_offer(offer(SAVE, "https://a-rather-long-site-name.example.com", "a-fairly-long-user-name@example.com"))
    card.fit_to(MAX_WIDTH)
    assert card.height() >= short

def test_the_card_leaves_room_for_its_shadow(card):
    card.show_offer(offer())
    card.fit_to(MAX_WIDTH)
    needed = card.layout().contentsMargins().top() + card.layout().contentsMargins().bottom() + card._pad * 2 + card._shadow_dy
    assert card.height() >= needed + card.accept_button.sizeHint().height()

@pytest.fixture
def make_env(app, tmp_path, monkeypatch):
    monkeypatch.setattr(login_controller, "POLL_MS", 60)
    monkeypatch.setattr(login_controller, "MAX_POLLS", 12)
    monkeypatch.setattr(login_controller, "ARM_MS", 400)
    server, port = server_for(tmp_path)
    profile = create_private_profile()
    made = []

    def make(backend=None):
        backend = backend or Backend()
        worker = VaultWorker(Vault(backend), threaded=False)
        storage = Storage()
        window = MainWindow(profile=profile, storage=storage, vault=worker)
        show_and_settle(window)
        env = Env(window, storage, backend, worker, f"http://localhost:{port}")
        made.append(env)
        return env

    yield make
    for env in made:
        env.window.close()
        delete_qobject(env.window)
    QTest.qWait(100)
    delete_qobject(profile)
    server.shutdown()

def offered(make_env):
    env = make_env()
    log_in(env)
    wait_for_offer(env)
    return env

def test_the_card_sits_under_the_address_bar_like_the_permission_popover(make_env):
    env = offered(make_env)
    window = env.window
    window._place_permission_popover()
    assert window.login_card.pos() == window.permission_popover.pos()
    assert window.login_card.parent() is window._body
    assert window.login_card.width() <= MAX_WIDTH

def test_the_card_follows_the_window_when_it_is_resized(make_env):
    env = offered(make_env)
    window = env.window
    window.resize(700, 500)
    QTest.qWait(300)
    assert window.login_card.isVisible()
    window._place_permission_popover()
    assert window.login_card.pos() == window.permission_popover.pos()
    window.resize(1000, 700)
    QTest.qWait(300)
    assert window.login_card.pos() == window.permission_popover.pos()

def test_the_card_stays_inside_the_window_when_it_gets_narrow(make_env):
    env = offered(make_env)
    window = env.window
    window.resize(1100, 700)
    QTest.qWait(300)
    wide = window.login_card.width()
    window.resize(window.minimumWidth(), 600)
    QTest.qWait(300)
    card = window.login_card
    assert card.isVisible()
    assert card.geometry().right() <= window._body.width()
    assert card.width() <= wide

def test_the_card_hides_in_the_map_and_returns_with_the_page(make_env):
    env = offered(make_env)
    env.window.open_map()
    assert not env.window.login_card.isVisible()
    env.window.close_map()
    assert wait_until(lambda: env.window.login_card.isVisible())

def test_the_card_gives_way_to_panels_and_dialogs(make_env):
    env = offered(make_env)
    env.window.open_history()
    assert not env.window.login_card.isVisible()
    env.window.dismiss_panels()
    assert wait_until(lambda: env.window.login_card.isVisible())
    env.window.open_settings_dialog()
    assert not env.window.login_card.isVisible()
    env.window.close_settings_dialog()
    assert wait_until(lambda: env.window.login_card.isVisible())

def test_a_permission_request_comes_before_the_login_card(make_env):
    env = offered(make_env)
    window = env.window
    window.manager.permissions.add(env.node, FakePermission())
    assert window.permission_popover.isVisible()
    assert not window.login_card.isVisible()
    window._answer_permission("block")
    assert window.login_card.isVisible()
    assert not window.permission_popover.isVisible()

def test_the_card_shows_the_offer_of_the_page_in_front(make_env):
    env = offered(make_env)
    window = env.window
    assert "alice" in window.login_card.message.text()
    window.new_page()
    assert not window.login_card.isVisible()

def test_answering_the_card_hides_it_and_returns_to_the_page(make_env):
    env = offered(make_env)
    env.window.login_card.decline_button.click()
    assert not env.window.login_card.isVisible()
    assert env.window.view.hasFocus() or not env.window.isActiveWindow()

def test_a_private_window_has_no_login_support_at_all(app, tmp_path):
    profile = create_private_profile()
    backend = Backend()
    worker = VaultWorker(Vault(backend), threaded=False)
    window = MainWindow(profile=profile, private=True, storage=Storage(), vault=worker)
    show_and_settle(window)
    try:
        assert window.logins is None
        assert window.manager.login_bridge_of(window.manager.current_id) is None
        assert not window.login_card.isVisible()
        window._sync_permission_popover()
        assert not window.login_card.isVisible()
    finally:
        window.close()
        delete_qobject(window)
        QTest.qWait(100)
        delete_qobject(profile)

def test_a_window_without_storage_has_no_login_support(app):
    window = MainWindow(vault=VaultWorker(Vault(Backend()), threaded=False))
    try:
        assert window.logins is None
        assert window.manager.login_bridge_of(window.manager.current_id) is None
    finally:
        window.close()
        delete_qobject(window)

def test_a_window_given_no_vault_cannot_save(make_env, app):
    storage = Storage()
    window = MainWindow(storage=storage)
    try:
        assert window.logins is not None
        assert window.logins._vault.available is False
    finally:
        window.close()
        delete_qobject(window)

def test_closing_a_window_closes_its_login_controller(make_env):
    env = make_env()
    controller = env.controller
    env.window.close()
    assert controller._closed is True

def test_normal_windows_share_the_vault_and_private_ones_never_get_it(app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    worker = VaultWorker(Vault(Backend()), threaded=False)
    store = Storage(tmp_path / "guild.db")
    manager = WindowManager(storage=store, vault=worker, restore_session=False)
    try:
        first = manager.open_window()
        second = manager.open_window()
        private = manager.open_private_window()
        assert first.logins._vault is worker and second.logins._vault is worker
        assert private.logins is None
    finally:
        manager.shutdown()
        QTest.qWait(200)
        store.close()

def test_cleaning_browsing_data_keeps_the_saved_logins_and_the_vault(app):
    storage = Storage()
    backend = Backend()
    storage.add_login("https://example.com", "alice")
    backend.data[("Guild https://example.com", "alice")] = "s3cret"
    DataCleaner(FakeProfile(permissions=1), storage).clear()
    assert [login.username for login in storage.logins()] == ["alice"]
    assert backend.data == {("Guild https://example.com", "alice"): "s3cret"}

def test_the_requirements_list_the_keyring_package():
    lines = (ROOT / "requirements.txt").read_text().split()
    assert any(line.startswith("keyring==") for line in lines)
    assert any(line.startswith("PySide6==") for line in lines)

SCRIPT = """
import sys
from PySide6.QtWidgets import QApplication

QApplication.exec = staticmethod(lambda: 0)
import guild.ui.window_manager as manager_module

original = manager_module.WindowManager.__init__

def spy(self, *args, **kwargs):
    vault = kwargs.get("vault")
    print("VAULT", type(vault).__name__, vault.available if vault is not None else None)
    original(self, *args, **kwargs)

manager_module.WindowManager.__init__ = spy
sys.argv = ["main.py", "about:blank"]
import main
sys.exit(main.main())
"""

def test_the_application_starts_with_a_vault_worker(tmp_path):
    env = dict(os.environ)
    env["XDG_DATA_HOME"] = str(tmp_path / "data")
    env["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    env["XDG_CACHE_HOME"] = str(tmp_path / "cache")
    result = subprocess.run([sys.executable, "-c", SCRIPT], cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stderr[-1500:]
    line = next(line for line in result.stdout.splitlines() if line.startswith("VAULT"))
    assert line.split()[1] == "VaultWorker" and line.split()[2] in ("True", "False")
