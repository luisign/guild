import sqlite3
import threading
import time
import pytest

pytest.importorskip("PySide6.QtWidgets")

from guild.core.login_removal import remove_logins
from guild.core.logins import UnavailableVault, Vault
from guild.core.storage import Storage
from guild.core.vault_worker import VaultWorker
from tests.helpers import wait_until

A = "https://a.com"
B = "https://b.com"

class Backend:
    def __init__(self, delay=0.0):
        self.data = {}
        self.delay = delay
        self.fail_for = set()
        self.deleted = []

    def set_password(self, service, username, password):
        self.data[(service, username)] = password

    def get_password(self, service, username):
        return self.data.get((service, username))

    def delete_password(self, service, username):
        time.sleep(self.delay)
        if username in self.fail_for:
            raise RuntimeError("negado")
        self.deleted.append((service, username))
        del self.data[(service, username)]

@pytest.fixture
def setup(app):
    made = []

    def build(threaded=False, delay=0.0, vault=None):
        backend = Backend(delay)
        storage = Storage(":memory:")
        worker = VaultWorker(vault if vault is not None else Vault(backend), threaded=threaded)
        made.append((storage, worker))
        for origin, user in ((A, "alice"), (A, "bob"), (B, "alice")):
            storage.add_login(origin, user)
            backend.data[(f"Guild {origin}", user)] = f"senha-{user}"
        return storage, worker, backend

    yield build
    for storage, worker in made:
        worker.shutdown()
        storage.close()

def users(storage):
    return sorted((login.origin, login.username) for login in storage.logins())

def run(storage, worker, entries):
    answers = []
    remove_logins(storage, worker, entries, answers.append)
    assert wait_until(lambda: len(answers) >= 1)
    return answers

def test_a_login_is_removed_from_the_keyring_and_from_the_database(setup):
    storage, worker, backend = setup()
    answers = run(storage, worker, [(A, "alice")])
    assert answers == [[]]
    assert ("Guild https://a.com", "alice") not in backend.data
    assert users(storage) == [(A, "bob"), (B, "alice")]

def test_only_the_asked_logins_are_touched(setup):
    storage, worker, backend = setup()
    run(storage, worker, [(A, "bob")])
    assert backend.data[("Guild https://a.com", "alice")] == "senha-alice"
    assert backend.data[("Guild https://b.com", "alice")] == "senha-alice"
    assert backend.deleted == [("Guild https://a.com", "bob")]

def test_every_login_can_be_removed_at_once(setup):
    storage, worker, backend = setup()
    answers = run(storage, worker, [(A, "alice"), (A, "bob"), (B, "alice")])
    assert answers == [[]]
    assert backend.data == {}
    assert storage.logins() == []

def test_an_empty_list_answers_at_once_and_touches_nothing(setup):
    storage, worker, backend = setup()
    answers = []
    remove_logins(storage, worker, [], answers.append)
    assert answers == [[]]
    assert len(storage.logins()) == 3
    assert backend.deleted == []

def test_repeated_entries_are_removed_once(setup):
    storage, worker, backend = setup()
    answers = run(storage, worker, [(A, "alice"), (A, "alice")])
    assert answers == [[]]
    assert backend.deleted == [("Guild https://a.com", "alice")]

def test_repeated_entries_that_fail_are_reported_once(setup):
    storage, worker, backend = setup()
    backend.fail_for.add("alice")
    answers = run(storage, worker, [(A, "alice"), (A, "alice")])
    assert answers == [[(A, "alice")]]

def test_a_keyring_failure_keeps_the_database_row_and_is_reported(setup):
    storage, worker, backend = setup()
    backend.fail_for.add("alice")
    answers = run(storage, worker, [(A, "alice")])
    assert answers == [[(A, "alice")]]
    assert (A, "alice") in users(storage)
    assert backend.data[("Guild https://a.com", "alice")] == "senha-alice"

def test_a_partial_failure_removes_what_it_can_and_reports_the_rest(setup):
    storage, worker, backend = setup()
    backend.fail_for.add("bob")
    answers = run(storage, worker, [(A, "alice"), (A, "bob"), (B, "alice")])
    assert answers == [[(A, "bob")]]
    assert users(storage) == [(A, "bob")]
    assert list(backend.data) == [("Guild https://a.com", "bob")]

def test_the_answer_comes_once_and_only_after_the_last_job(setup):
    storage, worker, backend = setup(threaded=True, delay=0.05)
    answers = []
    remove_logins(storage, worker, [(A, "alice"), (A, "bob"), (B, "alice")], answers.append)
    assert answers == []
    assert wait_until(lambda: len(answers) == 1)
    assert answers == [[]]
    assert storage.logins() == []
    time.sleep(0.2)
    assert len(answers) == 1

def test_the_answer_comes_on_the_main_thread(setup):
    storage, worker, backend = setup(threaded=True)
    seen = []
    remove_logins(storage, worker, [(A, "alice")], lambda failed: seen.append(threading.current_thread()))
    assert wait_until(lambda: len(seen) == 1)
    assert seen[0] is threading.main_thread()

def test_an_unavailable_keyring_removes_nothing_and_reports_everything(setup):
    storage, worker, backend = setup(vault=UnavailableVault())
    answers = run(storage, worker, [(A, "alice"), (B, "alice")])
    assert answers == [[(A, "alice"), (B, "alice")]]
    assert len(storage.logins()) == 3

def test_a_database_failure_is_reported_and_does_not_stop_the_others(setup):
    storage, worker, backend = setup()
    real = storage.delete_login

    def flaky(origin, username):
        if username == "bob":
            raise sqlite3.OperationalError("disco cheio")
        return real(origin, username)

    storage.delete_login = flaky
    answers = run(storage, worker, [(A, "alice"), (A, "bob"), (B, "alice")])
    assert answers == [[(A, "bob")]]
    assert users(storage) == [(A, "bob")]
