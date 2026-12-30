import threading
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QUrl, Qt
from PySide6.QtTest import QSignalSpy, QTest
from shiboken6 import delete as delete_qobject
from guild.core import login_controller
from guild.core.login_controller import FAILED, SAVE, UNAVAILABLE, UPDATE
from guild.core.logins import MAX_PASSWORD, UnavailableVault, Vault
from guild.core.storage import Storage
from guild.core.vault_worker import VaultWorker
from guild.ui.browser_profile import create_private_profile
from guild.ui.login_bridge import LoginBridge
from guild.ui.main_window import MainWindow
from tests.helpers import click, element_center, make_page, run_js, serve_directory, show_and_settle, wait_until

FORM = (
    '<form id="f" action="{action}" {attributes}><input id="u" type="text">'
    '<input id="p" type="password"><button id="b" type="submit">Entrar</button></form>'
)

PAGES = {
    "login.html": FORM.format(action="ok.html", attributes="") + "<h1>login</h1>",
    "other.html": FORM.format(action="ok.html", attributes="") + "<h1>outra</h1>",
    "ok.html": "<h1>bem-vindo</h1>",
    "bad.html": FORM.format(action="bad.html", attributes="") + "<h1>senha errada</h1>",
    "wrong.html": FORM.format(action="bad.html", attributes="") + "<h1>login</h1>",
    "spa.html": FORM.format(
        action="",
        attributes="onsubmit=\"event.preventDefault();setTimeout(()=>document.getElementById('f').remove(),250)\"",
    ),
    "spa_fail.html": FORM.format(action="", attributes='onsubmit="event.preventDefault()"'),
    "delayed.html": FORM.format(
        action="", attributes="onsubmit=\"event.preventDefault();setTimeout(()=>location.href='ok.html',400)\""
    ),
}

class Backend:
    def __init__(self):
        self.data = {}
        self.reads = 0
        self.writes = 0
        self.fail_reads = False
        self.fail_writes = False
        self.fail_deletes = False
        self.deletes = 0

    def set_password(self, service, username, password):
        self.writes += 1
        if self.fail_writes:
            raise RuntimeError("não gravou")
        self.data[(service, username)] = password

    def get_password(self, service, username):
        self.reads += 1
        if self.fail_reads:
            raise RuntimeError("não leu")
        return self.data.get((service, username))

    def delete_password(self, service, username):
        self.deletes += 1
        if self.fail_deletes:
            raise RuntimeError("não apagou")
        del self.data[(service, username)]

class GatedBackend(Backend):
    def __init__(self):
        super().__init__()
        self.entered = threading.Event()
        self.gate = threading.Event()

    def get_password(self, service, username):
        self.entered.set()
        self.gate.wait(15)
        return super().get_password(service, username)

class Env:
    def __init__(self, window, storage, backend, worker, base):
        self.window = window
        self.storage = storage
        self.backend = backend
        self.worker = worker
        self.base = base
        self.controller = window.logins

    @property
    def node(self):
        return self.window.manager.current_id

    @property
    def origin(self):
        return self.base

    def key(self, username="alice"):
        return (f"Guild {self.origin}", username)

    def seed(self, username="alice", password="s3cret"):
        self.backend.data[self.key(username)] = password
        self.storage.add_login(self.origin, username)

    def offer(self):
        return self.controller.offer(self.node)

def server_for(tmp_path):
    for name, body in PAGES.items():
        (tmp_path / name).write_text(f"<!doctype html><title>{name}</title>{body}", encoding="utf-8")
    return serve_directory(tmp_path)

@pytest.fixture(scope="module")
def shared_profile(app):
    profile = create_private_profile()
    yield profile
    QTest.qWait(200)
    delete_qobject(profile)

@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr(login_controller, "POLL_MS", 60)
    monkeypatch.setattr(login_controller, "MAX_POLLS", 12)
    monkeypatch.setattr(login_controller, "ARM_MS", 400)
    server, port = server_for(tmp_path)
    yield f"http://localhost:{port}"
    server.shutdown()

@pytest.fixture
def make_env(app, shared_profile, site):
    made = []

    def make(backend=None, vault=None, threaded=False):
        backend = backend if backend is not None else Backend()
        worker = VaultWorker(vault if vault is not None else Vault(backend), threaded=threaded)
        storage = Storage()
        window = MainWindow(profile=shared_profile, storage=storage, vault=worker)
        show_and_settle(window)
        env = Env(window, storage, backend, worker, site)
        made.append(env)
        return env

    yield make
    for env in made:
        env.worker.shutdown()
        env.window.close()
        delete_qobject(env.window)
    QTest.qWait(100)

def open_page(env, name="login.html"):
    spy = QSignalSpy(env.window.manager.login_form_seen)
    env.window.navigate(f"{env.base}/{name}")
    assert wait_until(lambda: spy.count() >= 1)
    return spy

def submit(env, username="alice", password="s3cret"):
    page = env.window.page
    run_js(
        page,
        "document.getElementById('u').value = %r; document.getElementById('p').value = %r; 0" % (username, password),
    )
    click(env.window.view, element_center(page, "b"))

def log_in(env, username="alice", password="s3cret", name="login.html"):
    open_page(env, name)
    submit(env, username, password)

def wait_for_offer(env, kind=None):
    assert wait_until(lambda: env.offer() is not None and (kind is None or env.offer().kind == kind), 8000)
    return env.offer()

def stays_without_offer(env, milliseconds=1200):
    QTest.qWait(milliseconds)
    return env.offer() is None

def password_field(env):
    return run_js(env.window.page, "document.getElementById('p') ? document.getElementById('p').value : null")

@pytest.fixture
def fills(monkeypatch):
    calls = []
    real = LoginBridge.fill

    def spy(self, origin, username, password, callback=None):
        calls.append((origin, username, password))
        real(self, origin, username, password, callback)

    monkeypatch.setattr(LoginBridge, "fill", spy)
    return calls

def test_a_login_that_leads_to_a_page_without_a_form_offers_to_save_it(make_env):
    env = make_env()
    log_in(env)
    offer = wait_for_offer(env)
    assert (offer.kind, offer.origin, offer.username, offer.password) == (SAVE, env.origin, "alice", "s3cret")
    assert env.backend.writes == 0 and env.storage.logins() == []
    assert env.window.login_card.isVisible()

def test_saving_puts_the_password_in_the_vault_and_the_site_in_the_database(make_env):
    env = make_env()
    log_in(env)
    wait_for_offer(env)
    env.window.login_card.accept_button.click()
    assert wait_until(lambda: env.storage.logins())
    saved = env.storage.logins()[0]
    assert (saved.origin, saved.username) == (env.origin, "alice")
    assert env.backend.data == {env.key(): "s3cret"}
    assert env.offer() is None and not env.window.login_card.isVisible()

def test_the_password_never_reaches_the_database(make_env, tmp_path):
    env = make_env()
    log_in(env, password="un1que-s3cret-value")
    wait_for_offer(env)
    env.window.login_card.accept_button.click()
    assert wait_until(lambda: env.storage.logins())
    dump = "\n".join(env.storage._conn.iterdump())
    assert "un1que-s3cret-value" not in dump

def test_not_now_forgets_the_login_and_saves_nothing(make_env):
    env = make_env()
    log_in(env)
    wait_for_offer(env)
    env.window.login_card.decline_button.click()
    QTest.qWait(300)
    assert env.offer() is None and not env.window.login_card.isVisible()
    assert env.backend.writes == 0 and env.storage.logins() == []

def test_closing_the_card_counts_as_not_now(make_env):
    env = make_env()
    log_in(env)
    wait_for_offer(env)
    env.window.login_card.close_button.click()
    assert env.offer() is None and env.storage.logins() == []

def test_a_failed_login_that_shows_the_form_again_is_not_offered(make_env):
    env = make_env()
    log_in(env, name="wrong.html")
    assert stays_without_offer(env)
    assert env.controller._candidates == {}

def test_a_form_the_page_removes_without_navigating_is_offered(make_env):
    env = make_env()
    log_in(env, name="spa.html")
    offer = wait_for_offer(env)
    assert (offer.kind, offer.username) == (SAVE, "alice")

def test_a_form_that_stays_on_the_page_is_not_offered_and_the_wait_ends(make_env):
    env = make_env()
    log_in(env, name="spa_fail.html")
    assert stays_without_offer(env, 1500)
    assert env.controller._candidates == {}

def test_a_login_that_navigates_after_a_delay_is_offered_once_the_new_page_loads(make_env):
    env = make_env()
    log_in(env, name="delayed.html")
    offer = wait_for_offer(env)
    assert offer.username == "alice"
    assert env.window.page.url().path().endswith("ok.html")

def test_an_unchanged_saved_password_is_not_offered_again(make_env):
    env = make_env()
    env.seed("alice", "s3cret")
    log_in(env, "alice", "s3cret", name="other.html")
    assert stays_without_offer(env)

def test_a_changed_password_offers_an_update_that_replaces_it(make_env):
    env = make_env()
    env.seed("alice", "old")
    log_in(env, "alice", "new", name="other.html")
    offer = wait_for_offer(env)
    assert (offer.kind, offer.password) == (UPDATE, "new")
    env.window.login_card.accept_button.click()
    assert wait_until(lambda: env.backend.data[env.key()] == "new")
    assert len(env.storage.logins()) == 1

def test_a_login_the_vault_lost_is_offered_as_a_new_save(make_env):
    env = make_env()
    env.storage.add_login(env.origin, "alice")
    log_in(env, "alice", "s3cret", name="other.html")
    assert wait_for_offer(env).kind == SAVE

def test_an_unreadable_vault_makes_no_offer_when_comparing(make_env):
    env = make_env()
    env.seed("alice", "old")
    env.backend.fail_reads = True
    log_in(env, "alice", "new", name="other.html")
    assert stays_without_offer(env)

def test_a_second_account_on_the_same_site_is_offered_and_kept_apart(make_env):
    env = make_env()
    env.seed("alice", "one")
    log_in(env, "bob", "two", name="other.html")
    offer = wait_for_offer(env)
    assert (offer.kind, offer.username) == (SAVE, "bob")
    env.window.login_card.accept_button.click()
    assert wait_until(lambda: len(env.storage.logins()) == 2)
    assert env.backend.data[env.key("alice")] == "one" and env.backend.data[env.key("bob")] == "two"

def test_a_vault_that_cannot_store_shows_a_failure_and_saves_nothing(make_env):
    env = make_env()
    log_in(env)
    wait_for_offer(env)
    env.backend.fail_writes = True
    env.window.login_card.accept_button.click()
    offer = wait_for_offer(env, FAILED)
    assert offer.username == "alice" and offer.password == ""
    assert env.storage.logins() == []
    assert env.window.login_card.isVisible()
    assert not env.window.login_card.decline_button.isVisible()
    env.window.login_card.accept_button.click()
    assert env.offer() is None

def test_without_a_keyring_the_user_is_told_once(make_env):
    env = make_env(vault=UnavailableVault())
    log_in(env)
    offer = wait_for_offer(env, UNAVAILABLE)
    assert (offer.username, offer.password) == ("", "")
    env.window.login_card.accept_button.click()
    assert env.offer() is None
    log_in(env, name="other.html")
    assert stays_without_offer(env)
    assert env.controller._candidates == {}
    assert env.storage.logins() == []

def test_a_second_window_does_not_repeat_the_keyring_notice(make_env):
    env = make_env(vault=UnavailableVault())
    env.worker.unavailable_noticed = True
    log_in(env)
    assert stays_without_offer(env)

def test_a_newer_login_replaces_an_unanswered_offer(make_env):
    env = make_env()
    log_in(env, "alice", "one")
    wait_for_offer(env)
    log_in(env, "bob", "two", name="other.html")
    assert wait_until(lambda: env.offer() is not None and env.offer().username == "bob", 8000)

@pytest.mark.parametrize("claimed, username, password", [
    ("https://evil.example", "alice", "s3cret"),
    ("http://localhost:1", "alice", "s3cret"),
    ("", "alice", "s3cret"),
    (None, "", "s3cret"),
    (None, "   ", "s3cret"),
    (None, "alice", ""),
    (None, "a" * 300, "s3cret"),
    (None, "alice", "p" * (MAX_PASSWORD + 1)),
])
def test_a_report_that_does_not_check_out_is_ignored(make_env, claimed, username, password):
    env = make_env()
    open_page(env)
    env.window.manager.login_submitted.emit(env.node, env.origin if claimed is None else claimed, username, password)
    assert stays_without_offer(env, 700)
    assert env.controller._candidates == {}

def test_a_report_for_a_page_that_is_gone_is_ignored(make_env):
    env = make_env()
    open_page(env)
    env.window.manager.login_submitted.emit(9999, env.origin, "alice", "s3cret")
    assert env.controller._candidates == {}

def test_a_local_file_never_gets_an_offer(make_env, tmp_path):
    env = make_env()
    path = tmp_path / "local.html"
    path.write_text("<!doctype html><title>l</title>" + FORM.format(action="", attributes=""), encoding="utf-8")
    env.window.navigate(path.as_uri())
    assert wait_until(lambda: env.window.page.title() == "l")
    env.window.manager.login_submitted.emit(env.node, "null", "alice", "s3cret")
    env.window.manager.login_submitted.emit(env.node, "file://", "alice", "s3cret")
    assert stays_without_offer(env, 500)

def test_a_page_showing_an_error_is_never_a_login_site(make_env, fills):
    env = make_env()
    env.seed()
    page = env.window.manager.page_of(env.node)
    open_page(env)
    page.displayed_error = "network"
    env.backend.reads = 0
    env.window.manager.login_form_seen.emit(env.node)
    QTest.qWait(300)
    assert env.backend.reads == 0

def test_a_saved_login_fills_the_form_when_the_page_opens(make_env, fills):
    env = make_env()
    env.seed("alice", "s3cret")
    env.window.navigate(f"{env.base}/login.html")
    assert wait_until(lambda: password_field(env) == "s3cret", 10000)
    assert run_js(env.window.page, "document.getElementById('u').value") == "alice"
    assert fills == [(env.origin, "alice", "s3cret")]

def test_two_saved_logins_for_a_site_are_never_filled(make_env, fills):
    env = make_env()
    env.seed("alice", "one")
    env.seed("bob", "two")
    open_page(env)
    QTest.qWait(600)
    assert fills == [] and password_field(env) == ""
    assert env.backend.reads == 0

def test_a_site_with_no_saved_login_is_left_alone(make_env, fills):
    env = make_env()
    open_page(env)
    QTest.qWait(400)
    assert fills == [] and env.backend.reads == 0

def test_a_login_for_another_site_is_not_used(make_env, fills):
    env = make_env()
    env.backend.data[("Guild https://other.example", "alice")] = "x"
    env.storage.add_login("https://other.example", "alice")
    open_page(env)
    QTest.qWait(400)
    assert fills == [] and env.backend.reads == 0

def test_a_login_the_vault_no_longer_holds_is_forgotten(make_env, fills):
    env = make_env()
    env.storage.add_login(env.origin, "alice")
    open_page(env)
    assert wait_until(lambda: env.storage.logins() == [])
    assert fills == []

def test_a_vault_that_fails_to_read_fills_nothing_and_keeps_the_login(make_env, fills):
    env = make_env()
    env.seed()
    env.backend.fail_reads = True
    open_page(env)
    QTest.qWait(700)
    assert fills == [] and len(env.storage.logins()) == 1

def test_without_a_keyring_nothing_is_filled(make_env, fills):
    env = make_env(vault=UnavailableVault())
    env.storage.add_login(env.origin, "alice")
    open_page(env)
    QTest.qWait(500)
    assert fills == [] and len(env.storage.logins()) == 1

def test_a_page_that_changed_while_the_keyring_answered_is_not_filled(make_env, fills, tmp_path):
    backend = GatedBackend()
    env = make_env(backend=backend, threaded=True)
    env.seed()
    env.window.navigate(f"{env.base}/login.html")
    assert wait_until(backend.entered.is_set, 10000)
    local = make_page(tmp_path, "away.html", "away")
    env.window.navigate(local)
    assert wait_until(lambda: env.window.page.title() == "away")
    backend.gate.set()
    QTest.qWait(700)
    assert fills == []

def test_a_page_closed_while_the_keyring_answered_is_not_filled(make_env, fills):
    backend = GatedBackend()
    env = make_env(backend=backend, threaded=True)
    env.seed()
    env.window.new_page()
    env.window.navigate(f"{env.base}/login.html")
    assert wait_until(backend.entered.is_set, 10000)
    env.window.manager.close_page(env.node)
    backend.gate.set()
    QTest.qWait(700)
    assert fills == []

def test_a_filled_form_that_is_submitted_unchanged_makes_no_offer(make_env, fills):
    env = make_env()
    env.seed("alice", "s3cret")
    env.window.navigate(f"{env.base}/login.html")
    assert wait_until(lambda: password_field(env) == "s3cret", 10000)
    click(env.window.view, element_center(env.window.page, "b"))
    assert stays_without_offer(env)

def test_an_offer_survives_the_redirects_that_follow_a_login(make_env):
    env = make_env()
    log_in(env)
    offer = wait_for_offer(env)
    env.window.navigate(f"{env.base}/ok.html")
    QTest.qWait(150)
    assert env.offer() is offer

def test_an_offer_is_dropped_when_the_user_moves_on_after_a_few_seconds(make_env):
    env = make_env()
    log_in(env)
    offer = wait_for_offer(env)
    assert wait_until(lambda: offer.armed, 3000)
    env.window.navigate(f"{env.base}/ok.html")
    assert wait_until(lambda: env.offer() is None, 5000)
    assert not env.window.login_card.isVisible()
    assert env.storage.logins() == []

def test_closing_the_page_forgets_the_offer_and_the_pending_login(make_env):
    env = make_env()
    log_in(env)
    wait_for_offer(env)
    first = env.node
    env.window.new_page()
    env.window.manager.close_page(first)
    assert env.controller.offer(first) is None
    assert first not in env.controller._candidates

def test_closing_the_controller_ends_everything(make_env):
    env = make_env()
    log_in(env)
    wait_for_offer(env)
    env.controller.close()
    assert env.offer() is None
    env.window.manager.login_submitted.emit(env.node, env.origin, "alice", "s3cret")
    assert env.controller._candidates == {}

def test_an_offer_belongs_to_its_own_page(make_env):
    env = make_env()
    log_in(env)
    wait_for_offer(env)
    first = env.node
    env.window.new_page()
    assert env.controller.offer(env.node) is None
    assert env.controller.offer(first) is not None
    assert not env.window.login_card.isVisible()
    env.window.manager.activate(first)
    assert wait_until(lambda: env.window.login_card.isVisible())

def test_deciding_with_no_offer_is_harmless(make_env):
    env = make_env()
    env.controller.accept(env.node)
    env.controller.decline(env.node)
    env.controller.forget(env.node)
    assert env.backend.writes == 0

def test_the_offer_changed_signal_names_the_page(make_env):
    env = make_env()
    spy = QSignalSpy(env.controller.offer_changed)
    log_in(env)
    wait_for_offer(env)
    assert [spy.at(index)[0] for index in range(spy.count())] == [env.node]
    env.window.login_card.decline_button.click()
    assert spy.count() == 2

def test_calls_about_an_unknown_page_do_nothing_and_do_not_raise(make_env):
    env = make_env()
    open_page(env)
    env.controller._on_submitted(9999, env.origin, "alice", "s3cret")
    env.controller._on_form_seen(9999)
    assert env.controller._candidates == {}
    assert env.offer() is None

def test_a_login_is_not_followed_once_the_keyring_notice_has_been_given(make_env):
    env = make_env(vault=UnavailableVault())
    open_page(env)
    env.worker.unavailable_noticed = True
    env.controller._on_submitted(env.node, env.origin, "alice", "s3cret")
    assert env.controller._candidates == {}

def test_a_new_login_clears_the_old_offer_while_it_is_being_judged(make_env):
    env = make_env()
    log_in(env, "alice", "one")
    wait_for_offer(env)
    env.controller._on_submitted(env.node, env.origin, "bob", "two")
    assert env.offer() is None

@pytest.mark.parametrize("answer", ["", None])
def test_a_page_that_cannot_answer_the_probe_never_gets_an_offer(make_env, monkeypatch, answer):
    monkeypatch.setattr(LoginBridge, "probe", lambda self, callback: callback(answer))
    env = make_env()
    log_in(env)
    assert stays_without_offer(env, 1500)
    assert env.controller._candidates == {}

def test_dismissing_the_keyring_notice_stores_nothing(make_env):
    env = make_env(vault=UnavailableVault())
    log_in(env)
    wait_for_offer(env, UNAVAILABLE)
    env.window.login_card.accept_button.click()
    assert stays_without_offer(env, 500)
    assert env.storage.logins() == []

def test_dismissing_a_failure_does_not_try_to_store_again(make_env):
    backend = Backend()
    backend.fail_writes = True
    env = make_env(backend)
    log_in(env)
    wait_for_offer(env, SAVE)
    env.window.login_card.accept_button.click()
    wait_for_offer(env, FAILED)
    writes = backend.writes
    env.window.login_card.accept_button.click()
    assert stays_without_offer(env, 400)
    assert backend.writes == writes

def test_a_stale_wait_does_not_touch_a_newer_login(make_env):
    env = make_env()
    open_page(env)
    controller = env.controller
    controller._on_submitted(env.node, env.origin, "alice", "one")
    old = controller._candidates[env.node]
    controller._on_submitted(env.node, env.origin, "bob", "two")
    new = controller._candidates[env.node]
    old.polls = login_controller.MAX_POLLS
    controller._poll(env.node, old)
    assert controller._candidates.get(env.node) is new

def click_remove_row(panel, row):
    zone = panel.list.remove_zone(row)
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, zone.center())

def test_a_saved_login_shows_up_in_the_panel_and_its_removal_stops_the_filling(make_env, fills):
    env = make_env()
    log_in(env)
    wait_for_offer(env)
    env.window.login_card.accept_button.click()
    assert wait_until(lambda: env.storage.logins())
    env.window.open_logins()
    panel = env.window.logins_panel
    assert [(row.title, row.subtitle, row.url) for row in panel.rows] == [("localhost:" + env.origin.rsplit(":", 1)[1], "alice", env.origin)]
    click_remove_row(panel, 0)
    click_remove_row(panel, 0)
    assert wait_until(lambda: env.storage.logins() == [])
    assert env.backend.data == {}
    assert env.backend.deletes == 1
    env.window.dismiss_panels()
    open_page(env)
    QTest.qWait(600)
    assert fills == [] and password_field(env) == ""

def test_a_login_whose_removal_fails_in_the_keyring_is_kept_and_still_fills(make_env, fills):
    env = make_env()
    env.seed("alice", "s3cret")
    env.backend.fail_deletes = True
    env.window.open_logins()
    panel = env.window.logins_panel
    click_remove_row(panel, 0)
    click_remove_row(panel, 0)
    assert wait_until(lambda: panel.note.isVisible())
    assert len(env.storage.logins()) == 1
    assert env.backend.data == {env.key(): "s3cret"}
    env.window.dismiss_panels()
    env.window.navigate(f"{env.base}/login.html")
    assert wait_until(lambda: password_field(env) == "s3cret", 10000)
