import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtTest import QSignalSpy, QTest
from guild.core.navigation_graph import NavigationGraph
from guild.core.page_manager import PageManager
from guild.core.session import SessionPage, SessionSnapshot
from guild.ui.main_window import MainWindow
from tests.helpers import make_page, show_and_settle, wait_until
from tests.test_permissions import FakePermission

def page(page_id, parent_id=None, url="https://a.com", title="", x=0.0, y=0.0, order=None):
    return SessionPage(page_id, parent_id, url, title, x, y, page_id if order is None else order)

@pytest.fixture
def pages(tmp_path):
    return {name: make_page(tmp_path, f"{name}.html", f"Pagina {name.upper()}") for name in "abcd"}

def saved_map(pages):
    return SessionSnapshot(
        (
            page(1, None, pages["a"], "Pagina A", 0.0, 0.0),
            page(2, 1, pages["b"], "Pagina B", 40.5, -10.0),
            page(3, 2, pages["c"], "Pagina C", 80.0, 20.0),
        ),
        2,
    )

@pytest.fixture
def window(app, pages):
    win = MainWindow(start_url=pages["d"])
    show_and_settle(win)
    assert wait_until(lambda: win.page.title() == "Pagina D")
    yield win
    win.close()

def test_resetting_a_graph_empties_it_but_never_reuses_ids():
    graph = NavigationGraph()
    first = graph.create()
    graph.create(parent_id=first.id)
    before = graph.next_id
    graph.reset()
    assert len(graph) == 0
    assert graph.active_id is None
    assert graph.recent_ids == []
    assert graph.next_id == before
    assert graph.create().id == before

def test_the_next_id_starts_at_one_and_follows_the_pages():
    graph = NavigationGraph()
    assert graph.next_id == 1
    graph.create()
    assert graph.next_id == 2

def test_replace_refuses_an_empty_map_and_changes_nothing(window):
    ids = [n.id for n in window.manager.graph.nodes()]
    assert window.manager.replace(SessionSnapshot((), None)) is False
    assert window.manager.replace(SessionSnapshot((page(1),), None)) is False
    assert [n.id for n in window.manager.graph.nodes()] == ids
    assert window.manager.stack.count() == 1

def test_replace_swaps_the_whole_map_for_the_saved_one(window, pages):
    manager = window.manager
    old_ids = {n.id for n in manager.graph.nodes()}
    assert manager.replace(saved_map(pages)) is True
    nodes = manager.graph.nodes()
    assert len(nodes) == 3
    assert not old_ids & {n.id for n in nodes}
    first, second, third = nodes
    assert (first.parent_id, second.parent_id, third.parent_id) == (None, first.id, second.id)
    assert [n.url for n in nodes] == [pages["a"], pages["b"], pages["c"]]
    assert [n.title for n in nodes] == ["Pagina A", "Pagina B", "Pagina C"]
    assert (second.x, second.y) == (40.5, -10.0)
    assert manager.current_id == second.id
    assert manager.stack.count() == 3
    assert manager.stack.currentWidget() is manager.view_of(second.id)

def test_replacing_keeps_every_id_and_order_larger_than_all_that_came_before(window, pages):
    manager = window.manager
    first_round = {n.id for n in manager.graph.nodes()}
    manager.replace(saved_map(pages))
    second_round = {n.id for n in manager.graph.nodes()}
    manager.replace(saved_map(pages))
    third_round = {n.id for n in manager.graph.nodes()}
    assert max(first_round) < min(second_round) and max(second_round) < min(third_round)
    orders = [n.order for n in manager.graph.nodes()]
    assert orders == sorted(orders) and min(orders) > max(second_round)
    assert manager.graph.next_id > max(third_round)

def test_replacing_works_even_with_odd_ids_in_the_saved_map(window, pages):
    odd = SessionSnapshot((page(-4, None, pages["a"], order=-4), page(0, -4, pages["b"], order=0)), 0)
    assert window.manager.replace(odd) is True
    first, second = window.manager.graph.nodes()
    assert second.parent_id == first.id
    assert window.manager.current_id == second.id

def test_new_pages_after_a_replace_get_fresh_ids(window, pages):
    window.manager.replace(saved_map(pages))
    known = {n.id for n in window.manager.graph.nodes()}
    new_id = window.manager.open_page(pages["d"], parent_id=window.manager.current_id, activate=False)
    assert new_id not in known
    assert window.manager.graph.get(new_id).order > max(known)

def test_the_old_pages_are_announced_closed_before_the_new_ones_open(window, pages):
    manager = window.manager
    old_ids = [n.id for n in manager.graph.nodes()]
    events = []
    manager.page_closed.connect(lambda i: events.append(("closed", i)))
    manager.page_opened.connect(lambda i: events.append(("opened", i)))
    manager.replace(saved_map(pages))
    kinds = [kind for kind, _ in events]
    assert kinds == ["closed"] * len(old_ids) + ["opened"] * 3
    assert [i for kind, i in events if kind == "closed"] == old_ids

def test_the_active_page_is_announced_once_with_no_previous(window, pages):
    manager = window.manager
    spy = []
    manager.active_changed.connect(lambda current, previous: spy.append((current, previous)))
    manager.replace(saved_map(pages))
    assert spy == [(manager.current_id, None)]

def test_replacing_loads_nothing_until_a_page_is_needed(window, pages):
    manager = window.manager
    started = []
    manager.load_started.connect(started.append)
    manager.replace(saved_map(pages))
    QTest.qWait(300)
    assert started == []
    assert all(manager.is_pending(n.id) for n in manager.graph.nodes())
    assert manager.current_view.url().isEmpty()

def test_loading_the_pending_active_page_loads_only_that_one(window, pages):
    manager = window.manager
    manager.replace(saved_map(pages))
    active = manager.current_id
    manager.load_pending(active)
    assert wait_until(lambda: manager.page_of(active).title() == "Pagina B")
    assert not manager.is_pending(active)
    assert [n.id for n in manager.graph.nodes() if manager.is_pending(n.id)] == [
        n.id for n in manager.graph.nodes() if n.id != active
    ]

def test_loading_a_pending_page_twice_loads_it_once(window, pages):
    manager = window.manager
    manager.replace(saved_map(pages))
    active = manager.current_id
    started = []
    manager.load_started.connect(started.append)
    manager.load_pending(active)
    manager.load_pending(active)
    assert wait_until(lambda: manager.page_of(active).title() == "Pagina B")
    QTest.qWait(100)
    assert started == [active]

def test_loading_a_pending_page_that_does_not_exist_or_is_none_does_nothing(window, pages):
    window.manager.replace(saved_map(pages))
    window.manager.load_pending(None)
    window.manager.load_pending(12345)
    assert all(window.manager.is_pending(n.id) for n in window.manager.graph.nodes())

def test_a_page_loaded_this_way_reports_its_restored_address_once(window, pages):
    manager = window.manager
    manager.replace(saved_map(pages))
    active = manager.current_id
    manager.load_pending(active)
    assert manager.take_restored_url(active) == pages["b"]
    assert manager.take_restored_url(active) is None

def test_activating_another_pending_page_loads_it_as_usual(window, pages):
    manager = window.manager
    manager.replace(saved_map(pages))
    third = manager.graph.nodes()[2].id
    manager.activate(third)
    assert wait_until(lambda: manager.page_of(third).title() == "Pagina C")

def test_the_old_views_are_taken_off_the_stack(window, pages):
    manager = window.manager
    old_views = [manager.view_of(n.id) for n in manager.graph.nodes()]
    manager.replace(saved_map(pages))
    assert all(manager.stack.indexOf(view) == -1 for view in old_views)

def test_pages_can_be_closed_normally_after_a_replace(window, pages):
    manager = window.manager
    manager.replace(saved_map(pages))
    first, second, third = [n.id for n in manager.graph.nodes()]
    manager.close_page(second)
    assert [n.id for n in manager.graph.nodes()] == [first, third]
    assert manager.graph.get(third).parent_id == first
    assert manager.stack.count() == 2

def test_the_unseen_dot_is_cleared_by_a_replace(window, pages):
    window.manager.open_page(pages["a"], activate=False)
    assert window.manager.graph.has_unseen
    window.manager.replace(saved_map(pages))
    assert not window.manager.graph.has_unseen

def test_a_pending_permission_of_a_discarded_page_is_dropped(window, pages):
    manager = window.manager
    old = manager.current_id
    assert manager.permissions.add(old, FakePermission())
    assert manager.permissions.count(old) == 1
    manager.replace(saved_map(pages))
    assert manager.permissions.count(old) == 0

def dispose(manager):
    for node in list(manager.graph.nodes()):
        manager.close_page(node.id)
    manager.deleteLater()
    QTest.qWait(50)

def test_restore_loads_the_active_page_by_default_and_can_be_told_not_to(app, pages):
    eager = PageManager()
    lazy = PageManager()
    try:
        eager.restore(saved_map(pages))
        assert not eager.is_pending(2)
        assert eager.is_pending(1) and eager.is_pending(3)
        lazy.restore(saved_map(pages), load_active=False)
        assert all(lazy.is_pending(i) for i in (1, 2, 3))
        assert lazy.current_id == 2
        QTest.qWait(100)
    finally:
        dispose(eager)
        dispose(lazy)

def test_restore_still_only_works_on_an_empty_manager(window, pages):
    assert window.manager.restore(saved_map(pages), load_active=False) is False

def test_replacing_the_map_releases_the_old_pages(window, pages):
    from shiboken6 import isValid

    old_views = [entry.view for entry in window.manager._entries.values()]
    assert old_views
    window.manager.replace(saved_map(pages))
    assert wait_until(lambda: not any(isValid(view) for view in old_views), 5000)
