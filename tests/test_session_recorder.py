import sqlite3

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtTest import QTest

from guild.core.page_manager import PageManager
from guild.core.session_recorder import SAVE_DELAY_MS, SessionRecorder
from guild.core.storage import Storage
from tests.helpers import wait_until

DELAY = 60

class Spy:
    persistent = True

    def __init__(self, failures: int = 0):
        self.saved = []
        self.failures = failures

    def save_session(self, snapshot):
        if self.failures:
            self.failures -= 1
            raise sqlite3.OperationalError("database is locked")
        self.saved.append(snapshot)

@pytest.fixture
def manager(app):
    pm = PageManager()
    pm.open_page("about:blank")
    QTest.qWait(300)
    assert wait_until(lambda: not pm.is_loading(pm.current_id), 5000)
    yield pm
    for node_id in [n.id for n in pm.graph.nodes()]:
        pm.close_page(node_id)
    QTest.qWait(50)

@pytest.fixture
def spy():
    return Spy()

def recorder_for(manager, spy, delay=DELAY):
    return SessionRecorder(manager, spy, delay_ms=delay, parent=manager)

def test_nothing_is_written_until_something_changes(manager, spy):
    recorder_for(manager, spy)
    QTest.qWait(DELAY * 3)
    assert spy.saved == []

def test_a_change_is_written_after_the_delay_with_the_latest_state(manager, spy):
    recorder_for(manager, spy)
    child = manager.open_page("about:blank", parent_id=manager.current_id)
    assert spy.saved == []
    assert wait_until(lambda: len(spy.saved) == 1, 2000)
    assert [p.page_id for p in spy.saved[0].pages] == [1, child]
    assert spy.saved[0].active_id == child

def test_many_changes_in_a_row_are_grouped_into_one_write(manager, spy):
    recorder_for(manager, spy, delay=150)
    for _ in range(5):
        manager.open_page("about:blank")
        manager.move_node(manager.current_id, 5.0, 5.0)
    assert wait_until(lambda: len(spy.saved) == 1, 2000)
    QTest.qWait(300)
    assert len(spy.saved) == 1
    assert len(spy.saved[0].pages) == 6

def test_a_constant_stream_of_changes_still_gets_written(manager, spy):
    recorder_for(manager, spy, delay=100)
    for step in range(10):
        manager.move_node(manager.current_id, float(step), 0.0)
        QTest.qWait(40)
    assert len(spy.saved) >= 2

def test_each_kind_of_change_schedules_a_write(manager, spy):
    recorder = recorder_for(manager, spy, delay=10_000)
    first = manager.current_id

    def triggers(action):
        recorder.save_now()
        assert not recorder.dirty
        action()
        return recorder.dirty

    assert triggers(lambda: manager.open_page("about:blank", activate=False))
    assert triggers(lambda: manager.activate(manager.graph.nodes()[-1].id))
    assert triggers(lambda: manager.activate(first))
    assert triggers(lambda: manager.move_node(first, 9.0, 9.0))
    assert triggers(lambda: manager.node_changed.emit(first))
    assert triggers(lambda: manager.close_page(manager.graph.nodes()[-1].id))

def test_flush_writes_immediately_only_when_something_changed(manager, spy):
    recorder = recorder_for(manager, spy, delay=10_000)
    recorder.flush()
    assert spy.saved == []
    manager.open_page("about:blank")
    recorder.flush()
    assert len(spy.saved) == 1 and not recorder.dirty
    recorder.flush()
    assert len(spy.saved) == 1
    QTest.qWait(50)
    assert len(spy.saved) == 1

def test_touch_marks_the_session_for_writing_without_any_page_change(manager, spy):
    recorder = recorder_for(manager, spy)
    recorder.touch()
    assert wait_until(lambda: len(spy.saved) == 1, 2000)

def test_stop_writes_pending_changes_and_then_ignores_everything(manager, spy):
    recorder = recorder_for(manager, spy, delay=10_000)
    manager.open_page("about:blank")
    recorder.stop()
    assert len(spy.saved) == 1 and not recorder.active
    manager.open_page("about:blank")
    manager.move_node(manager.current_id, 1.0, 1.0)
    recorder.touch()
    recorder.save_now()
    recorder.flush()
    QTest.qWait(50)
    assert len(spy.saved) == 1

def test_a_failed_write_is_logged_not_raised_and_is_retried(manager, caplog):
    failing = Spy(failures=1)
    recorder = recorder_for(manager, failing, delay=10_000)
    manager.open_page("about:blank")
    with caplog.at_level("WARNING", logger="guild.session"):
        recorder.save_now()
    assert recorder.dirty and failing.saved == []
    assert "database is locked" in caplog.text
    recorder.flush()
    assert len(failing.saved) == 1 and not recorder.dirty

def test_the_default_delay_is_about_two_seconds():
    assert SAVE_DELAY_MS == 2000

def test_it_writes_a_session_that_a_new_manager_can_restore(manager, tmp_path):
    store = Storage(tmp_path / "g.db")
    recorder = SessionRecorder(manager, store, delay_ms=10_000)
    child = manager.open_page("https://example.com/", parent_id=manager.current_id, load=False)
    manager.move_node(child, 77.0, 88.0)
    recorder.flush()
    snapshot = store.load_session()
    assert snapshot.active_id == child
    node = [p for p in snapshot.pages if p.page_id == child][0]
    assert (node.parent_id, node.x, node.y, node.url) == (1, 77.0, 88.0, "https://example.com/")
    store.close()
