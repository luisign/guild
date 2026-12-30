import threading
import time
import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QObject
from guild.core.logins import Vault, VaultError
from guild.core.vault_worker import Outcome, VaultWorker
from tests.helpers import wait_until

class Backend:
    def __init__(self, delay=0.0):
        self.data = {}
        self.threads = []
        self.delay = delay

    def set_password(self, service, username, password):
        self.threads.append(threading.current_thread())
        time.sleep(self.delay)
        if password == "boom":
            raise RuntimeError("falhou")
        self.data[(service, username)] = password

    def get_password(self, service, username):
        self.threads.append(threading.current_thread())
        time.sleep(self.delay)
        return self.data.get((service, username))

    def delete_password(self, service, username):
        self.threads.append(threading.current_thread())
        time.sleep(self.delay)
        if username == "boom":
            raise RuntimeError("falhou")
        del self.data[(service, username)]

@pytest.fixture
def make(app):
    made = []

    def build(threaded=True, delay=0.0):
        backend = Backend(delay)
        worker = VaultWorker(Vault(backend), threaded=threaded)
        made.append(worker)
        return worker, backend

    yield build
    for worker in made:
        worker.shutdown()

def test_a_stored_password_can_be_read_back(make):
    worker, _ = make()
    results = []
    worker.store("https://a.com", "alice", "one", results.append)
    assert wait_until(lambda: len(results) == 1)
    worker.read("https://a.com", "alice", results.append)
    assert wait_until(lambda: len(results) == 2)
    assert results[0] == Outcome(value=None) and results[0].ok
    assert results[1].value == "one"

def test_callbacks_run_on_the_main_thread_and_the_keyring_does_not(make):
    worker, backend = make()
    seen = []
    worker.store("https://a.com", "alice", "one", lambda outcome: seen.append(threading.current_thread()))
    assert wait_until(lambda: len(seen) == 1)
    assert seen[0] is threading.main_thread()
    assert backend.threads and all(thread is not threading.main_thread() for thread in backend.threads)

def test_the_keyring_thread_never_keeps_the_application_alive(make):
    worker, backend = make()
    worker.read("https://a.com", "alice", lambda outcome: None)
    assert wait_until(lambda: backend.threads)
    assert backend.threads[0].daemon is True

def test_a_slow_keyring_does_not_block_the_caller(make):
    worker, _ = make(delay=0.4)
    results = []
    started = time.monotonic()
    worker.read("https://a.com", "alice", results.append)
    assert time.monotonic() - started < 0.2
    assert not results
    assert wait_until(lambda: results)

def test_jobs_run_in_the_order_they_were_submitted(make):
    worker, _ = make(delay=0.02)
    order = []
    for index in range(6):
        worker.store("https://a.com", f"user{index}", "x", lambda outcome, index=index: order.append(index))
    assert wait_until(lambda: len(order) == 6)
    assert order == list(range(6))

def test_results_without_a_thread_are_delivered_in_the_order_they_were_asked(make):
    worker, _ = make(threaded=False)
    order = []
    for index in range(4):
        worker.store("https://a.com", f"user{index}", "x", lambda outcome, index=index: order.append(index))
    assert order == []
    assert wait_until(lambda: len(order) == 4, 2000)
    assert order == [0, 1, 2, 3]

def test_a_failure_arrives_as_an_outcome_and_the_worker_goes_on(make):
    worker, _ = make()
    results = []
    worker.store("https://a.com", "alice", "boom", results.append)
    worker.store("https://a.com", "alice", "fine", results.append)
    assert wait_until(lambda: len(results) == 2)
    assert not results[0].ok and isinstance(results[0].error, VaultError)
    assert results[0].value is None
    assert results[1].ok

def test_without_a_thread_the_result_still_arrives_after_the_call_returns(make):
    worker, backend = make(threaded=False)
    results = []
    worker.store("https://a.com", "alice", "one", results.append)
    assert results == []
    assert wait_until(lambda: len(results) == 1, 2000)
    assert backend.threads == [threading.main_thread()]
    worker.read("https://a.com", "alice", results.append)
    assert wait_until(lambda: len(results) == 2, 2000)
    assert results[1].value == "one"

def test_availability_follows_the_vault(app):
    from guild.core.logins import UnavailableVault

    assert VaultWorker(Vault(Backend())).available is True
    assert VaultWorker(UnavailableVault()).available is False

def test_the_notice_flag_starts_clear(app):
    from guild.core.logins import UnavailableVault

    assert VaultWorker(UnavailableVault()).unavailable_noticed is False

def test_shutdown_without_any_job_is_harmless(app):
    worker = VaultWorker(Vault(Backend()))
    worker.shutdown()
    worker.shutdown()

def test_the_worker_is_a_qobject_owned_by_its_parent(app):
    parent = QObject()
    worker = VaultWorker(Vault(Backend()), parent)
    assert worker.parent() is parent

def test_an_outcome_reports_whether_it_succeeded():
    assert Outcome(value="x").ok
    assert Outcome().ok
    assert not Outcome(error=RuntimeError("x")).ok

def test_a_password_is_deleted_off_the_main_thread_and_the_answer_comes_back_on_it(make):
    worker, backend = make()
    worker.store("https://a.com", "alice", "one", lambda outcome: None)
    seen = []
    worker.delete("https://a.com", "alice", lambda outcome: seen.append((outcome, threading.current_thread())))
    assert wait_until(lambda: len(seen) == 1)
    assert seen[0][0].ok
    assert seen[0][1] is threading.main_thread()
    assert ("Guild https://a.com", "alice") not in backend.data
    assert all(thread is not threading.main_thread() for thread in backend.threads)

def test_a_failed_delete_arrives_as_an_outcome_with_the_error(make):
    worker, backend = make()
    backend.data[("Guild https://a.com", "boom")] = "x"
    seen = []
    worker.delete("https://a.com", "boom", seen.append)
    assert wait_until(lambda: len(seen) == 1)
    assert not seen[0].ok
    assert isinstance(seen[0].error, VaultError)
    assert backend.data[("Guild https://a.com", "boom")] == "x"
