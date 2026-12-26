import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtTest import QSignalSpy, QTest
from guild.core.map_tracker import MapTracker, Origin
from guild.core.session import SessionPage, SessionSnapshot
from guild.ui.main_window import MainWindow
from tests.helpers import make_page, show_and_settle, wait_until

@pytest.fixture
def pages(tmp_path):
    return {name: make_page(tmp_path, f"{name}.html", f"Pagina {name.upper()}") for name in "abc"}

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    yield win
    win.close()

def page(page_id, parent_id=None, url="https://a.com", title="", x=0.0, y=0.0):
    return SessionPage(page_id, parent_id, url, title, x, y, page_id)

def saved_map(pages):
    return SessionSnapshot(
        (page(1, None, pages["a"], "A"), page(2, 1, pages["b"], "B", 10.0, 10.0), page(3, 1, pages["c"], "C", 20.0, 0.0)),
        2,
    )

def saved(window):
    window.map_tracker.mark_saved(Origin(1, "Mapa"))

def test_a_fresh_blank_map_has_nothing_to_lose(window):
    assert window.map_tracker.origin is None
    assert window.map_tracker.unsaved is False

def test_a_single_page_with_an_address_is_something_to_lose(window, pages):
    window.navigate(pages["a"])
    assert wait_until(lambda: window.map_tracker.unsaved)

def test_a_second_blank_page_is_something_to_lose(window):
    window.manager.open_page("about:blank", activate=False)
    assert window.map_tracker.unsaved is True

def test_going_back_to_a_single_blank_page_is_nothing_to_lose_again(window):
    extra = window.manager.open_page("about:blank", activate=False)
    assert window.map_tracker.unsaved
    window.manager.close_page(extra)
    assert window.map_tracker.unsaved is False

def test_saving_marks_the_origin_and_clears_the_unsaved_state(window):
    window.manager.open_page("about:blank", activate=False)
    spy = QSignalSpy(window.map_tracker.changed)
    saved(window)
    assert window.map_tracker.origin == Origin(1, "Mapa")
    assert window.map_tracker.unsaved is False
    assert spy.count() == 1

def test_adding_a_page_after_saving_makes_the_map_unsaved_and_removing_it_makes_it_saved_again(window):
    saved(window)
    extra = window.manager.open_page("about:blank", activate=False)
    assert window.map_tracker.unsaved is True
    window.manager.close_page(extra)
    assert window.map_tracker.unsaved is False

def test_closing_a_saved_page_makes_the_map_unsaved(window):
    extra = window.manager.open_page("about:blank", activate=False)
    saved(window)
    window.manager.close_page(extra)
    assert window.map_tracker.unsaved is True

def test_moving_a_page_makes_the_map_unsaved_and_moving_it_back_does_not(window):
    saved(window)
    node_id = window.manager.current_id
    x, y = window.manager.graph.get(node_id).x, window.manager.graph.get(node_id).y
    window.manager.move_node(node_id, x + 40.0, y)
    assert window.map_tracker.unsaved is True
    window.manager.move_node(node_id, x, y)
    assert window.map_tracker.unsaved is False

def test_a_tiny_move_below_one_pixel_is_not_a_change(window):
    saved(window)
    node_id = window.manager.current_id
    node = window.manager.graph.get(node_id)
    window.manager.move_node(node_id, node.x + 0.3, node.y - 0.3)
    assert window.map_tracker.unsaved is False

def test_switching_the_active_page_is_not_a_change(window):
    other = window.manager.open_page("about:blank", activate=False)
    saved(window)
    spy = QSignalSpy(window.map_tracker.changed)
    window.manager.activate(other)
    assert window.map_tracker.unsaved is False
    assert spy.count() == 0

def test_a_changed_title_alone_is_not_a_change(window):
    saved(window)
    node_id = window.manager.current_id
    window.manager.graph.update(node_id, title="Outro titulo")
    window.manager.node_changed.emit(node_id)
    assert window.map_tracker.unsaved is False

def test_a_different_address_is_a_change_and_a_cosmetic_one_is_not(window):
    node_id = window.manager.current_id
    window.manager.graph.update(node_id, url="https://a.com/x")
    window.manager.node_changed.emit(node_id)
    saved(window)
    for cosmetic in ("https://a.com/x/", "https://A.com/x#topo", "https://a.com/x#"):
        window.manager.graph.update(node_id, url=cosmetic)
        window.manager.node_changed.emit(node_id)
        assert window.map_tracker.unsaved is False
    window.manager.graph.update(node_id, url="https://a.com/y")
    window.manager.node_changed.emit(node_id)
    assert window.map_tracker.unsaved is True
    window.manager.graph.update(node_id, url="https://a.com/x")
    window.manager.node_changed.emit(node_id)
    assert window.map_tracker.unsaved is False

def test_the_changed_signal_fires_only_when_the_state_flips(window):
    saved(window)
    spy = QSignalSpy(window.map_tracker.changed)
    first = window.manager.open_page("about:blank", activate=False)
    second = window.manager.open_page("about:blank", activate=False)
    assert spy.count() == 1
    window.manager.close_page(first)
    assert spy.count() == 1
    window.manager.close_page(second)
    assert spy.count() == 2

def test_forgetting_the_origin_goes_back_to_judging_by_content(window):
    window.manager.open_page("about:blank", activate=False)
    saved(window)
    assert window.map_tracker.unsaved is False
    window.map_tracker.forget_origin()
    assert window.map_tracker.origin is None
    assert window.map_tracker.unsaved is True

def test_renaming_the_origin_announces_only_a_real_change(window):
    saved(window)
    spy = QSignalSpy(window.map_tracker.changed)
    window.map_tracker.rename_origin("Mapa")
    assert spy.count() == 0
    window.map_tracker.rename_origin("Novo nome")
    assert window.map_tracker.origin == Origin(1, "Novo nome")
    assert spy.count() == 1

def test_renaming_without_an_origin_does_nothing(window):
    spy = QSignalSpy(window.map_tracker.changed)
    window.map_tracker.rename_origin("Nome")
    assert window.map_tracker.origin is None
    assert spy.count() == 0

def test_an_opened_collection_starts_unmodified_even_though_its_pages_are_not_loaded(window, pages):
    window.manager.replace(saved_map(pages))
    window.map_tracker.mark_opened(Origin(7, "Colecao"))
    assert window.map_tracker.origin == Origin(7, "Colecao")
    assert window.map_tracker.unsaved is False

def test_loading_a_restored_page_does_not_count_as_a_change_even_when_it_redirects(window, pages):
    window.manager.replace(saved_map(pages))
    window.map_tracker.mark_opened(Origin(7, "Colecao"))
    active = window.manager.current_id
    window.manager.graph.update(active, url=pages["b"] + "?redirecionado=1")
    window.manager.node_changed.emit(active)
    assert window.map_tracker.unsaved is False
    window.manager.load_finished.emit(active, True)
    assert window.map_tracker.unsaved is False

def test_after_the_first_load_a_later_navigation_does_count(window, pages):
    window.manager.replace(saved_map(pages))
    window.map_tracker.mark_opened(Origin(7, "Colecao"))
    active = window.manager.current_id
    window.manager.load_finished.emit(active, True)
    window.manager.graph.update(active, url="https://outro.com/")
    window.manager.node_changed.emit(active)
    assert window.map_tracker.unsaved is True

def test_the_first_load_adopts_the_address_it_ended_on_as_the_saved_one(window, pages):
    window.manager.replace(saved_map(pages))
    window.map_tracker.mark_opened(Origin(7, "Colecao"))
    active = window.manager.current_id
    window.manager.graph.update(active, url=pages["b"] + "?final=1")
    window.manager.load_finished.emit(active, True)
    assert window.map_tracker.unsaved is False
    window.manager.graph.update(active, url=pages["b"])
    window.manager.node_changed.emit(active)
    assert window.map_tracker.unsaved is True

def test_a_load_that_fails_also_ends_the_settling(window, pages):
    window.manager.replace(saved_map(pages))
    window.map_tracker.mark_opened(Origin(7, "Colecao"))
    active = window.manager.current_id
    window.manager.load_finished.emit(active, False)
    window.manager.graph.update(active, url="https://outro.com/")
    window.manager.node_changed.emit(active)
    assert window.map_tracker.unsaved is True

def test_a_page_that_never_loaded_keeps_its_saved_address_and_stays_unmodified(window, pages):
    window.manager.replace(saved_map(pages))
    window.map_tracker.mark_opened(Origin(7, "Colecao"))
    other = window.manager.graph.nodes()[2].id
    window.manager.node_changed.emit(other)
    assert window.map_tracker.unsaved is False

def test_closing_a_page_still_being_settled_counts_as_a_change(window, pages):
    window.manager.replace(saved_map(pages))
    window.map_tracker.mark_opened(Origin(7, "Colecao"))
    third = window.manager.graph.nodes()[2].id
    window.manager.close_page(third)
    assert window.map_tracker.unsaved is True

def test_a_real_load_of_a_restored_page_leaves_the_map_unmodified(window, pages):
    window.manager.replace(saved_map(pages))
    window.map_tracker.mark_opened(Origin(7, "Colecao"))
    active = window.manager.current_id
    window.manager.load_pending(active)
    assert wait_until(lambda: window.manager.page_of(active).title() == "Pagina B")
    QTest.qWait(200)
    assert window.map_tracker.unsaved is False

def test_saving_after_opening_makes_every_page_final(window, pages):
    window.manager.replace(saved_map(pages))
    window.map_tracker.mark_opened(Origin(7, "Colecao"))
    active = window.manager.current_id
    window.map_tracker.mark_saved(Origin(7, "Colecao"))
    window.manager.graph.update(active, url="https://outro.com/")
    window.manager.node_changed.emit(active)
    assert window.map_tracker.unsaved is True

def test_the_tracker_can_be_built_on_a_bare_manager(app):
    from guild.core.page_manager import PageManager

    manager = PageManager()
    try:
        tracker = MapTracker(manager)
        assert tracker.unsaved is False
        manager.open_page("about:blank")
        assert tracker.unsaved is False
        manager.open_page("about:blank")
        assert tracker.unsaved is True
    finally:
        for node in list(manager.graph.nodes()):
            manager.close_page(node.id)
        manager.deleteLater()
        QTest.qWait(50)

def test_a_later_load_does_not_hide_a_navigation_made_after_the_first_one(window, pages):
    window.manager.replace(saved_map(pages))
    window.map_tracker.mark_opened(Origin(7, "Colecao"))
    active = window.manager.current_id
    window.manager.load_finished.emit(active, True)
    window.manager.graph.update(active, url="https://outro.com/")
    window.manager.node_changed.emit(active)
    assert window.map_tracker.unsaved is True
    window.manager.load_finished.emit(active, True)
    assert window.map_tracker.unsaved is True

def test_marking_saved_or_forgetting_always_announces_even_when_the_state_stays_the_same(window):
    spy = QSignalSpy(window.map_tracker.changed)
    saved(window)
    assert window.map_tracker.unsaved is False
    assert spy.count() == 1
    window.map_tracker.forget_origin()
    assert window.map_tracker.unsaved is False
    assert spy.count() == 2

def test_opening_a_collection_always_announces(window, pages):
    window.manager.replace(saved_map(pages))
    spy = QSignalSpy(window.map_tracker.changed)
    window.map_tracker.mark_opened(Origin(7, "Colecao"))
    assert spy.count() == 1
    window.map_tracker.mark_opened(Origin(7, "Colecao"))
    assert spy.count() == 2
