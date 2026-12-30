import sqlite3
import sys
import time
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from guild.core.logins import UnavailableVault, Vault
from guild.core.storage import NullStorage, Storage
from guild.core.vault_worker import VaultWorker
from guild.i18n import tr
from guild.ui.logins_panel import CONFIRM_TIMEOUT_MS, LoginsPanel
from guild.utils.time_format import format_visit_time
from tests.helpers import wait_until

NOW = int(time.time())
CTRL = Qt.KeyboardModifier.ControlModifier

SEED = (
    ("https://github.com", "alice", NOW - 500),
    ("https://exemplo.com", "Bob", NOW - 400),
    ("https://exemplo.com", "alice", NOW - 300),
    ("http://localhost:8000", "dev", NOW - 200),
)

class Backend:
    def __init__(self, delay=0.0):
        self.data = {}
        self.delay = delay
        self.fail_deletes = False

    def set_password(self, service, username, password):
        self.data[(service, username)] = password

    def get_password(self, service, username):
        return self.data.get((service, username))

    def delete_password(self, service, username):
        time.sleep(self.delay)
        if self.fail_deletes:
            raise RuntimeError("negado")
        del self.data[(service, username)]

@pytest.fixture
def storage():
    store = Storage(":memory:")
    yield store
    store.close()

@pytest.fixture
def make_panel(app, storage):
    made = []

    def build(seed=SEED, threaded=False, delay=0.0, vault=None, store=None):
        backend = Backend(delay)
        target = store if store is not None else storage
        for origin, username, when in seed:
            target.add_login(origin, username, when=when)
            backend.data[(f"Guild {origin}", username)] = f"segredo-{username}"
        worker = VaultWorker(vault if vault is not None else Vault(backend), threaded=threaded)
        panel = LoginsPanel(target, worker)
        panel.resize(460, 440)
        panel.open_panel()
        panel.show()
        QTest.qWait(30)
        made.append((panel, worker))
        return panel, worker, backend

    yield build
    for panel, worker in made:
        worker.shutdown()
        if shiboken6.isValid(panel):
            panel.deleteLater()

def stored(storage):
    return sorted((login.origin, login.username) for login in storage.logins())

def click_zone(panel, zone):
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, zone.center())

def click_remove(panel, row):
    click_zone(panel, panel.list.remove_zone(row))

def click_row(panel, row, modifiers=Qt.KeyboardModifier.NoModifier, button=Qt.MouseButton.LeftButton):
    center = panel.list.visualItemRect(panel.list.item(row)).center()
    QTest.mouseClick(panel.list.viewport(), button, modifiers, center)

def emitted(spy):
    return [spy.at(index) for index in range(spy.count())]

def titles(panel):
    return [row.title for row in panel.rows]

def pairs(panel):
    return [(row.title, row.subtitle) for row in panel.rows]

def test_the_panel_has_the_logins_texts(make_panel):
    panel, _, _ = make_panel()
    assert panel.heading_label.text() == tr("logins.heading")
    assert panel.search.placeholderText() == tr("logins.search")
    assert panel.clear_button.text() == tr("logins.remove_all")
    assert panel.clear_button.toolTip() == tr("logins.remove_all_tip")

def test_a_panel_that_was_never_opened_has_remove_all_off(app, storage):
    panel = LoginsPanel(storage, VaultWorker(UnavailableVault(), threaded=False))
    assert not panel.clear_button.isEnabled()
    assert not panel.note.isVisible()
    panel.deleteLater()

def test_logins_are_listed_by_site_and_then_by_username(make_panel):
    panel, _, _ = make_panel()
    assert pairs(panel) == [
        ("exemplo.com", "alice"),
        ("exemplo.com", "Bob"),
        ("github.com", "alice"),
        ("localhost:8000", "dev"),
    ]

def test_the_same_site_over_http_and_https_lists_the_insecure_one_first(make_panel, storage):
    panel, _, _ = make_panel(seed=(("http://a.com", "u", NOW), ("https://a.com", "u", NOW)))
    assert [row.url for row in panel.rows] == ["http://a.com", "https://a.com"]

def test_a_row_carries_the_origin_as_url_and_the_date_saved_as_meta(make_panel):
    panel, _, _ = make_panel()
    row = panel.rows[3]
    assert row.url == "http://localhost:8000"
    assert row.key == ("http://localhost:8000", "dev")
    assert row.meta == format_visit_time(NOW - 200)
    assert panel.list.item(3).toolTip() == "http://localhost:8000"

def test_no_row_ever_carries_a_password(make_panel):
    panel, _, _ = make_panel()
    for row in panel.rows:
        text = " ".join([str(row.key), row.title, row.subtitle, row.url, row.meta])
        assert "segredo" not in text

def test_an_empty_panel_shows_the_empty_message_and_turns_remove_all_off(make_panel):
    panel, _, _ = make_panel(seed=())
    assert panel.rows == []
    assert panel.empty_label.isVisible()
    assert panel.empty_label.text() == tr("logins.empty")
    assert not panel.clear_button.isEnabled()
    assert not panel.note.isVisible()
    panel.search.setText("   ")
    assert not panel.clear_button.isEnabled()

def test_search_matches_the_site(make_panel):
    panel, _, _ = make_panel()
    panel.search.setText("EXEMPLO")
    assert pairs(panel) == [("exemplo.com", "alice"), ("exemplo.com", "Bob")]

def test_search_matches_the_username_ignoring_case(make_panel):
    panel, _, _ = make_panel()
    panel.search.setText("bob")
    assert pairs(panel) == [("exemplo.com", "Bob")]

def test_search_does_not_look_at_the_scheme(make_panel):
    panel, _, _ = make_panel()
    panel.search.setText("https")
    assert panel.rows == []
    assert panel.empty_label.text() == tr("panel.no_results")

def test_remove_all_stays_on_while_a_search_finds_nothing(make_panel):
    panel, _, _ = make_panel()
    panel.search.setText("zzzz")
    assert panel.rows == []
    assert panel.clear_button.isEnabled()

def test_opening_a_row_asks_for_its_origin_on_the_same_page(make_panel):
    panel, _, _ = make_panel()
    spy = QSignalSpy(panel.open_requested)
    click_row(panel, 2)
    assert emitted(spy) == [["https://github.com", False]]

def test_control_click_and_middle_click_ask_for_a_new_page(make_panel):
    panel, _, _ = make_panel()
    spy = QSignalSpy(panel.open_requested)
    click_row(panel, 0, CTRL)
    click_row(panel, 0, button=Qt.MouseButton.MiddleButton)
    assert emitted(spy) == [["https://exemplo.com", True], ["https://exemplo.com", True]]

def test_enter_on_a_row_opens_its_origin(make_panel):
    panel, _, _ = make_panel()
    spy = QSignalSpy(panel.open_requested)
    panel.list.setCurrentRow(3)
    QTest.keyClick(panel.list, Qt.Key.Key_Return)
    assert emitted(spy) == [["http://localhost:8000", False]]

def test_the_first_remove_click_only_asks_for_confirmation(make_panel, storage):
    panel, _, backend = make_panel()
    spy = QSignalSpy(panel.removed)
    click_remove(panel, 1)
    assert panel.confirming_key == ("https://exemplo.com", "Bob")
    assert pairs(panel)[1] == ("exemplo.com", tr("logins.confirm_remove"))
    assert len(stored(storage)) == 4
    assert len(backend.data) == 4
    assert spy.count() == 0
    assert panel.confirm_timer.isActive()

def test_the_second_remove_click_deletes_the_login_from_the_keyring_and_the_database(make_panel, storage):
    panel, _, backend = make_panel()
    spy = QSignalSpy(panel.removed)
    click_remove(panel, 1)
    click_remove(panel, 1)
    assert wait_until(lambda: len(stored(storage)) == 3)
    assert ("https://exemplo.com", "Bob") not in stored(storage)
    assert ("Guild https://exemplo.com", "Bob") not in backend.data
    assert len(backend.data) == 3
    assert titles(panel) == ["exemplo.com", "github.com", "localhost:8000"]
    assert panel.confirming_key is None
    assert not panel.confirm_timer.isActive()
    assert spy.count() == 1
    assert not panel.busy

def test_the_delete_key_works_like_the_remove_button(make_panel, storage):
    panel, _, _ = make_panel()
    panel.list.setCurrentRow(2)
    QTest.keyClick(panel.list, Qt.Key.Key_Delete)
    assert panel.confirming_key == ("https://github.com", "alice")
    QTest.keyClick(panel.list, Qt.Key.Key_Delete)
    assert wait_until(lambda: ("https://github.com", "alice") not in stored(storage))
    assert len(stored(storage)) == 3

def test_the_confirmation_goes_away_after_the_timeout(make_panel, storage):
    panel, _, _ = make_panel()
    assert CONFIRM_TIMEOUT_MS == 4000
    assert panel.confirm_timer.interval() == CONFIRM_TIMEOUT_MS
    assert panel.confirm_timer.isSingleShot()
    click_remove(panel, 0)
    panel.confirm_timer.timeout.emit()
    assert panel.confirming_key is None
    assert pairs(panel)[0] == ("exemplo.com", "alice")
    click_remove(panel, 0)
    assert panel.confirming_key == ("https://exemplo.com", "alice")
    assert len(stored(storage)) == 4

def test_confirming_another_row_moves_the_confirmation(make_panel, storage):
    panel, _, _ = make_panel()
    click_remove(panel, 0)
    click_remove(panel, 2)
    assert panel.confirming_key == ("https://github.com", "alice")
    assert pairs(panel)[0] == ("exemplo.com", "alice")
    assert pairs(panel)[2] == ("github.com", tr("logins.confirm_remove"))
    assert len(stored(storage)) == 4

def test_closing_the_panel_forgets_the_confirmation(make_panel, storage):
    panel, _, _ = make_panel()
    click_remove(panel, 0)
    panel.close_panel()
    assert panel.confirming_key is None
    assert not panel.confirm_timer.isActive()
    panel.open_panel()
    assert pairs(panel)[0] == ("exemplo.com", "alice")
    assert len(stored(storage)) == 4

def test_remove_all_asks_first_with_the_number_of_passwords(make_panel, storage):
    panel, _, backend = make_panel()
    assert panel.clear_button.isEnabled()
    panel.clear_button.click()
    assert panel.confirming_all
    assert panel.clear_button.text() == tr("logins.confirm_all_other", count=4)
    assert panel.clear_button.property("confirming") is True
    assert panel.confirm_timer.isActive()
    assert len(stored(storage)) == 4
    assert len(backend.data) == 4

def test_remove_all_with_one_password_uses_the_singular(make_panel):
    panel, _, _ = make_panel(seed=(("https://a.com", "u", NOW),))
    panel.clear_button.click()
    assert panel.clear_button.text() == tr("logins.confirm_all_one")

def test_the_second_click_on_remove_all_deletes_everything(make_panel, storage):
    panel, _, backend = make_panel()
    spy = QSignalSpy(panel.removed)
    panel.clear_button.click()
    panel.clear_button.click()
    assert wait_until(lambda: stored(storage) == [])
    assert backend.data == {}
    assert panel.rows == []
    assert panel.empty_label.text() == tr("logins.empty")
    assert panel.clear_button.text() == tr("logins.remove_all")
    assert panel.clear_button.property("confirming") is False
    assert not panel.clear_button.isEnabled()
    assert not panel.confirm_timer.isActive()
    assert spy.count() == 1

def test_remove_all_ignores_the_search_filter(make_panel, storage):
    panel, _, backend = make_panel()
    panel.search.setText("github")
    assert len(panel.rows) == 1
    panel.clear_button.click()
    assert panel.clear_button.text() == tr("logins.confirm_all_other", count=4)
    panel.clear_button.click()
    assert wait_until(lambda: stored(storage) == [])
    assert backend.data == {}

def test_the_remove_all_confirmation_expires(make_panel, storage):
    panel, _, _ = make_panel()
    panel.clear_button.click()
    panel.confirm_timer.timeout.emit()
    assert not panel.confirming_all
    assert panel.clear_button.text() == tr("logins.remove_all")
    assert panel.clear_button.property("confirming") is False
    panel.clear_button.click()
    assert panel.confirming_all
    assert len(stored(storage)) == 4

def test_asking_to_remove_one_cancels_the_remove_all_confirmation(make_panel):
    panel, _, _ = make_panel()
    panel.clear_button.click()
    click_remove(panel, 0)
    assert not panel.confirming_all
    assert panel.clear_button.text() == tr("logins.remove_all")
    assert panel.confirming_key == ("https://exemplo.com", "alice")

def test_asking_to_remove_all_cancels_the_single_confirmation(make_panel):
    panel, _, _ = make_panel()
    click_remove(panel, 0)
    panel.clear_button.click()
    assert panel.confirming_key is None
    assert panel.confirming_all
    assert pairs(panel)[0] == ("exemplo.com", "alice")

def test_closing_the_panel_forgets_the_remove_all_confirmation(make_panel):
    panel, _, _ = make_panel()
    panel.clear_button.click()
    panel.close_panel()
    assert not panel.confirming_all
    assert panel.clear_button.text() == tr("logins.remove_all")
    assert not panel.confirm_timer.isActive()

def test_a_keyring_failure_keeps_the_login_and_says_so(make_panel, storage):
    panel, _, backend = make_panel()
    backend.fail_deletes = True
    spy = QSignalSpy(panel.removed)
    click_remove(panel, 0)
    click_remove(panel, 0)
    assert wait_until(lambda: spy.count() == 1)
    assert len(stored(storage)) == 4
    assert len(backend.data) == 4
    assert panel.note.isVisible()
    assert panel.note.text() == tr("logins.failed_one")
    assert panel.note.property("failed") is True
    assert titles(panel)[0] == "exemplo.com"
    assert not panel.busy

def test_a_partial_failure_counts_what_was_not_removed(make_panel, storage):
    panel, _, backend = make_panel()
    backend.fail_deletes = True
    panel.clear_button.click()
    panel.clear_button.click()
    assert wait_until(lambda: panel.note.isVisible())
    assert panel.note.text() == tr("logins.failed_other", count=4)
    assert len(stored(storage)) == 4
    assert panel.clear_button.isEnabled()

def test_the_failure_note_goes_away_on_the_next_confirmation_and_on_reopening(make_panel):
    panel, _, backend = make_panel()
    backend.fail_deletes = True
    click_remove(panel, 0)
    click_remove(panel, 0)
    assert wait_until(lambda: panel.note.isVisible())
    click_remove(panel, 1)
    assert not panel.note.isVisible()
    click_remove(panel, 1)
    assert wait_until(lambda: panel.note.isVisible())
    panel.close_panel()
    panel.open_panel()
    assert not panel.note.isVisible()

def test_asking_to_remove_all_clears_an_old_failure_note(make_panel):
    panel, _, backend = make_panel()
    backend.fail_deletes = True
    click_remove(panel, 0)
    click_remove(panel, 0)
    assert wait_until(lambda: panel.note.isVisible())
    panel.clear_button.click()
    assert not panel.note.isVisible()

def test_a_removal_after_a_failure_works_once_the_keyring_recovers(make_panel, storage):
    panel, _, backend = make_panel()
    backend.fail_deletes = True
    click_remove(panel, 0)
    click_remove(panel, 0)
    assert wait_until(lambda: panel.note.isVisible())
    backend.fail_deletes = False
    click_remove(panel, 0)
    click_remove(panel, 0)
    assert wait_until(lambda: len(stored(storage)) == 3)
    assert not panel.note.isVisible()

def test_without_a_keyring_logins_are_listed_but_nothing_can_be_removed(make_panel, storage):
    panel, _, _ = make_panel(vault=UnavailableVault())
    assert len(panel.rows) == 4
    assert panel.note.isVisible()
    assert panel.note.text() == tr("logins.unavailable")
    assert panel.note.property("failed") is False
    assert not panel.clear_button.isEnabled()
    click_remove(panel, 0)
    assert pairs(panel)[0] == ("exemplo.com", "alice")
    assert not panel.confirm_timer.isActive()
    click_remove(panel, 0)
    assert panel.confirming_key is None
    assert panel.note.text() == tr("logins.unavailable")
    assert len(stored(storage)) == 4
    panel.clear_button.click()
    panel._on_clear_clicked()
    assert not panel.confirming_all
    assert panel.heading_label.geometry().bottom() < panel.note.geometry().top() < panel.search.geometry().top()

def test_the_unavailable_note_is_hidden_when_there_is_nothing_listed(make_panel):
    panel, _, _ = make_panel(seed=(), vault=UnavailableVault())
    assert not panel.note.isVisible()

def test_while_a_removal_is_running_clicks_are_ignored_and_the_button_is_off(make_panel, storage):
    panel, _, backend = make_panel(threaded=True, delay=0.15)
    click_remove(panel, 0)
    click_remove(panel, 0)
    assert panel.busy
    assert not panel.clear_button.isEnabled()
    click_remove(panel, 1)
    assert panel.confirming_key is None
    panel.clear_button.click()
    panel._on_clear_clicked()
    assert not panel.confirming_all
    panel.search.setText("e")
    assert not panel.clear_button.isEnabled()
    assert wait_until(lambda: not panel.busy)
    assert len(stored(storage)) == 3
    assert panel.clear_button.isEnabled()

def test_a_panel_deleted_during_a_removal_does_not_break_the_late_answer(make_panel, storage, monkeypatch):
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *info: errors.append(info))
    panel, worker, backend = make_panel(threaded=True, delay=0.2)
    click_remove(panel, 0)
    click_remove(panel, 0)
    shiboken6.delete(panel)
    assert wait_until(lambda: len(stored(storage)) == 3)
    QTest.qWait(100)
    QApplication.processEvents()
    assert errors == []

def test_a_non_persistent_storage_shows_the_unavailable_message_and_no_removal(make_panel):
    panel, _, _ = make_panel(seed=(), store=NullStorage())
    assert panel.rows == []
    assert panel.empty_label.text() == tr("panel.unavailable")
    assert not panel.clear_button.isEnabled()
    panel.search.setText("x")
    assert not panel.clear_button.isEnabled()

def test_a_database_error_while_listing_shows_an_empty_list(make_panel, storage):
    panel, _, _ = make_panel()

    def broken():
        raise sqlite3.OperationalError("quebrou")

    storage.logins = broken
    panel.refresh()
    assert panel.rows == []

def test_a_database_error_while_counting_does_not_break_the_confirmation(make_panel, storage):
    panel, _, _ = make_panel()

    def broken(origin=None):
        raise sqlite3.OperationalError("quebrou")

    storage.logins = broken
    panel.clear_button.click()
    assert panel.confirming_all
    assert panel.clear_button.text() == tr("logins.confirm_all_other", count=0)

def test_a_database_error_while_reading_for_remove_all_removes_nothing(make_panel, storage):
    panel, _, backend = make_panel()
    panel.clear_button.click()

    def broken(origin=None):
        raise sqlite3.OperationalError("quebrou")

    storage.logins = broken
    panel.clear_button.click()
    assert not panel.busy
    assert len(backend.data) == 4
