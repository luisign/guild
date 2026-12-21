import sqlite3
import time
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from guild.core.storage import NullStorage, Storage
from guild.ui.main_window import MainWindow
from guild.i18n import tr
from tests.helpers import make_page, show_and_settle, wait_until

CTRL = Qt.KeyboardModifier.ControlModifier
NOW = int(time.time())

@pytest.fixture
def storage():
    store = Storage(":memory:")
    yield store
    store.close()

@pytest.fixture
def pages(tmp_path):
    return {name: make_page(tmp_path, f"{name}.html", f"Pagina {name.upper()}") for name in "abc"}

@pytest.fixture
def window(app, storage, pages):
    storage.add_visit(pages["a"], "Pagina A", when=NOW - 300)
    storage.add_visit(pages["b"], "Pagina B", when=NOW - 200)
    storage.add_visit("https://exemplo.org/sem-titulo", "", when=NOW - 100)
    win = MainWindow(storage=storage)
    show_and_settle(win)
    yield win
    win.close()

def panel_of(window):
    panel = window.history_panel
    assert panel.isVisible()
    return panel

def titles(panel):
    return [row.title for row in panel.rows]

def click_row(panel, row, modifiers=Qt.KeyboardModifier.NoModifier, button=Qt.MouseButton.LeftButton):
    center = panel.list.visualItemRect(panel.list.item(row)).center()
    QTest.mouseClick(panel.list.viewport(), button, modifiers, center)

def click_remove(panel, row):
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, panel.list.remove_zone(row).center())

def test_ctrl_h_opens_the_panel_with_the_newest_first(window, pages):
    window.shortcuts["Ctrl+H"].activated.emit()
    panel = panel_of(window)
    assert titles(panel) == ["https://exemplo.org/sem-titulo", "Pagina B", "Pagina A"]
    assert panel.rows[0].subtitle == "https://exemplo.org/sem-titulo"
    assert panel.rows[1].url == pages["b"]
    assert panel.rows[0].meta.startswith("Hoje, ")
    assert panel.search.hasFocus()
    assert panel.heading_label.text() == "Histórico"

def test_a_real_key_press_opens_and_closes_it(window):
    QTest.keyClick(window.view, Qt.Key.Key_H, CTRL)
    assert wait_until(lambda: window.history_panel.isVisible())
    QTest.keyClick(window.history_panel.search, Qt.Key.Key_H, CTRL)
    assert wait_until(lambda: not window.history_panel.isVisible())

def test_ctrl_h_toggles(window):
    window.shortcuts["Ctrl+H"].activated.emit()
    assert window.history_panel.isVisible()
    window.shortcuts["Ctrl+H"].activated.emit()
    assert not window.history_panel.isVisible()
    assert not window.panel_scrim.isVisible()

def test_the_menu_entry_opens_it(window):
    action = next(a for a in window.menu_button.menu().actions() if a.text().startswith("Histórico"))
    assert action.isEnabled()
    action.trigger()
    assert wait_until(lambda: window.history_panel.isVisible())

def test_escape_closes_and_returns_focus_to_the_page(window):
    window.address.setFocus()
    window.open_history()
    assert window.history_panel.search.hasFocus()
    QTest.keyClick(window.history_panel.search, Qt.Key.Key_Escape)
    assert not window.history_panel.isVisible()
    assert not window.panel_scrim.isVisible()
    assert wait_until(lambda: window.view.hasFocus() or window.view.focusProxy().hasFocus())
    assert not window.address.hasFocus()

def test_escape_inside_the_list_closes_too(window):
    window.open_history()
    QTest.keyClick(window.history_panel.search, Qt.Key.Key_Down)
    assert window.history_panel.list.hasFocus()
    QTest.keyClick(window.history_panel.list, Qt.Key.Key_Escape)
    assert not window.history_panel.isVisible()

def test_the_close_button_closes(window):
    window.open_history()
    window.history_panel.close_button.click()
    assert not window.history_panel.isVisible()

def test_clicking_outside_closes_without_reaching_the_page(window):
    window.open_history()
    QTest.mouseClick(window.panel_scrim, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, window.panel_scrim.rect().center())
    assert not window.history_panel.isVisible()
    assert not window.panel_scrim.isVisible()

def test_the_scrim_covers_the_whole_window_body_and_sits_below_the_panel(window):
    window.open_history()
    assert window.panel_scrim.geometry() == window._body.rect()
    children = window._body.children()
    assert children.index(window.panel_scrim) < children.index(window.history_panel)

def test_the_panel_sits_inside_the_content_area_below_the_bar(window):
    window.open_history()
    panel = window.history_panel
    area = window.content.geometry()
    assert panel.geometry().top() >= window.top_bar.geometry().bottom() - 8
    assert panel.geometry().right() <= area.right() + 1
    assert panel.geometry().bottom() <= area.bottom() + 1
    assert panel.height() <= 440 and panel.width() <= 460

def test_the_panel_follows_window_resizes(window):
    window.open_history()
    window.resize(700, 500)
    QTest.qWait(150)
    panel = window.history_panel
    area = window.content.geometry()
    assert panel.geometry().right() <= area.right() + 1
    assert panel.geometry().bottom() <= area.bottom() + 1
    assert window.panel_scrim.geometry() == window._body.rect()

def test_typing_filters_by_title_and_address(window):
    window.open_history()
    panel = window.history_panel
    QTest.keyClicks(panel.search, "pagina b")
    assert titles(panel) == ["Pagina B"]
    panel.search.clear()
    QTest.keyClicks(panel.search, "exemplo.org")
    assert titles(panel) == ["https://exemplo.org/sem-titulo"]
    panel.search.clear()
    assert len(panel.rows) == 3

def test_no_match_shows_a_message_instead_of_the_list(window):
    window.open_history()
    panel = window.history_panel
    QTest.keyClicks(panel.search, "zzzz")
    assert panel.rows == []
    assert panel.empty_label.isVisible() and not panel.list.isVisible()
    assert panel.empty_label.text() == "Nenhum resultado para a pesquisa."

def test_the_search_is_cleared_on_reopening(window):
    window.open_history()
    QTest.keyClicks(window.history_panel.search, "pagina")
    window.dismiss_panels()
    window.open_history()
    assert window.history_panel.search.text() == ""
    assert len(window.history_panel.rows) == 3

def test_an_empty_history_says_so(app):
    store = Storage(":memory:")
    win = MainWindow(storage=store)
    show_and_settle(win)
    try:
        win.open_history()
        panel = win.history_panel
        assert panel.empty_label.isVisible()
        assert panel.empty_label.text() == "Nenhuma página visitada ainda."
        assert not panel.clear_button.isEnabled()
    finally:
        win.close()
        store.close()

def test_without_storage_the_panel_explains_why_it_is_empty(app):
    win = MainWindow(storage=NullStorage())
    show_and_settle(win)
    try:
        win.open_history()
        assert "não está disponível" in win.history_panel.empty_label.text()
        assert not win.history_panel.clear_button.isEnabled()
    finally:
        win.close()

def test_clicking_a_row_opens_it_in_the_current_page(window, pages):
    window.open_history()
    click_row(window.history_panel, 1)
    assert not window.history_panel.isVisible()
    assert wait_until(lambda: window.page.title() == "Pagina B")
    assert len(window.manager.graph) == 1

def test_ctrl_click_opens_a_new_page_and_keeps_the_old_one(window, pages):
    first = window.manager.current_id
    window.open_history()
    click_row(window.history_panel, 2, CTRL)
    assert not window.history_panel.isVisible()
    graph = window.manager.graph
    assert len(graph) == 2
    assert window.manager.current_id != first
    assert graph.get(window.manager.current_id).parent_id is None
    assert wait_until(lambda: window.page.title() == "Pagina A")
    assert graph.get(first).url == "about:blank"

def test_middle_click_opens_a_new_page(window):
    window.open_history()
    click_row(window.history_panel, 1, button=Qt.MouseButton.MiddleButton)
    assert len(window.manager.graph) == 2
    assert wait_until(lambda: window.page.title() == "Pagina B")

def test_enter_in_the_search_opens_the_highlighted_row(window):
    window.open_history()
    QTest.keyClicks(window.history_panel.search, "pagina a")
    QTest.keyClick(window.history_panel.search, Qt.Key.Key_Return)
    assert wait_until(lambda: window.page.title() == "Pagina A")
    assert len(window.manager.graph) == 1

def test_ctrl_enter_in_the_search_opens_a_new_page(window):
    window.open_history()
    QTest.keyClicks(window.history_panel.search, "pagina a")
    QTest.keyClick(window.history_panel.search, Qt.Key.Key_Return, CTRL)
    assert len(window.manager.graph) == 2
    assert wait_until(lambda: window.page.title() == "Pagina A")

def test_enter_with_no_results_does_nothing(window):
    window.open_history()
    QTest.keyClicks(window.history_panel.search, "zzzz")
    QTest.keyClick(window.history_panel.search, Qt.Key.Key_Return)
    assert window.history_panel.isVisible()
    assert len(window.manager.graph) == 1

def test_arrow_keys_move_between_search_and_list(window):
    window.open_history()
    panel = window.history_panel
    QTest.keyClick(panel.search, Qt.Key.Key_Down)
    assert panel.list.hasFocus() and panel.list.currentRow() == 0
    QTest.keyClick(panel.list, Qt.Key.Key_Down)
    assert panel.list.currentRow() == 1
    QTest.keyClick(panel.list, Qt.Key.Key_Up)
    QTest.keyClick(panel.list, Qt.Key.Key_Up)
    assert panel.search.hasFocus()

def test_down_does_nothing_when_there_is_nothing_to_select(window):
    window.open_history()
    panel = window.history_panel
    QTest.keyClicks(panel.search, "zzzz")
    QTest.keyClick(panel.search, Qt.Key.Key_Down)
    assert panel.search.hasFocus()

def test_enter_in_the_list_opens_the_current_row(window):
    window.open_history()
    panel = window.history_panel
    QTest.keyClick(panel.search, Qt.Key.Key_Down)
    QTest.keyClick(panel.list, Qt.Key.Key_Down)
    QTest.keyClick(panel.list, Qt.Key.Key_Return)
    assert wait_until(lambda: window.page.title() == "Pagina B")

def test_ctrl_enter_in_the_list_opens_a_new_page(window):
    window.open_history()
    panel = window.history_panel
    QTest.keyClick(panel.search, Qt.Key.Key_Down)
    QTest.keyClick(panel.list, Qt.Key.Key_Down)
    QTest.keyClick(panel.list, Qt.Key.Key_Return, CTRL)
    assert len(window.manager.graph) == 2
    assert wait_until(lambda: window.page.title() == "Pagina B")

def test_the_remove_button_deletes_one_visit(window, storage):
    window.open_history()
    panel = window.history_panel
    click_remove(panel, 1)
    assert titles(panel) == ["https://exemplo.org/sem-titulo", "Pagina A"]
    assert [v.title for v in storage.visits()] == ["", "Pagina A"]
    assert panel.isVisible()

def test_delete_key_removes_the_current_row_and_keeps_the_position(window, storage):
    window.open_history()
    panel = window.history_panel
    QTest.keyClick(panel.search, Qt.Key.Key_Down)
    QTest.keyClick(panel.list, Qt.Key.Key_Down)
    QTest.keyClick(panel.list, Qt.Key.Key_Delete)
    assert titles(panel) == ["https://exemplo.org/sem-titulo", "Pagina A"]
    assert panel.list.currentRow() == 1
    assert len(storage.visits()) == 2

def test_removing_the_last_row_selects_the_new_last_one(window):
    window.open_history()
    panel = window.history_panel
    QTest.keyClick(panel.search, Qt.Key.Key_Down)
    QTest.keyClick(panel.list, Qt.Key.Key_Down)
    QTest.keyClick(panel.list, Qt.Key.Key_Down)
    QTest.keyClick(panel.list, Qt.Key.Key_Delete)
    assert panel.list.currentRow() == 1

def test_removing_while_searching_keeps_the_filter(window, storage):
    window.open_history()
    panel = window.history_panel
    QTest.keyClicks(panel.search, "pagina")
    click_remove(panel, 0)
    assert titles(panel) == ["Pagina A"]
    assert len(storage.visits()) == 2

def test_removing_everything_shows_the_empty_message(window):
    window.open_history()
    panel = window.history_panel
    for _ in range(3):
        click_remove(panel, 0)
    assert panel.rows == []
    assert panel.empty_label.text() == "Nenhuma página visitada ainda."

def test_remove_requests_for_unknown_rows_are_ignored(window, storage):
    window.open_history()
    window.history_panel._on_remove_row(9)
    window.history_panel._on_remove_row(-1)
    assert len(storage.visits()) == 3

def test_clearing_everything_needs_a_second_click(window, storage):
    window.open_history()
    panel = window.history_panel
    assert panel.clear_button.isEnabled() and panel.clear_button.text() == tr("history.clear")
    panel.clear_button.click()
    assert panel.confirming and panel.clear_button.text() == tr("history.confirm")
    assert len(storage.visits()) == 3
    panel.clear_button.click()
    assert not panel.confirming and panel.clear_button.text() == tr("history.clear")
    assert storage.visits() == []
    assert panel.rows == []
    assert not panel.clear_button.isEnabled()

def test_the_confirmation_expires(window, storage):
    window.open_history()
    panel = window.history_panel
    panel.confirm_timer.setInterval(50)
    panel.clear_button.click()
    assert panel.confirming
    assert wait_until(lambda: not panel.confirming, 2000)
    assert len(storage.visits()) == 3
    assert panel.clear_button.text() == tr("history.clear")

def test_closing_cancels_a_pending_confirmation(window, storage):
    window.open_history()
    panel = window.history_panel
    panel.clear_button.click()
    window.dismiss_panels()
    window.open_history()
    assert not panel.confirming
    panel.clear_button.click()
    assert len(storage.visits()) == 3

def test_clearing_while_filtering_still_clears_everything(window, storage):
    window.open_history()
    panel = window.history_panel
    QTest.keyClicks(panel.search, "pagina a")
    panel.clear_button.click()
    panel.clear_button.click()
    assert storage.visits() == []

def test_the_clear_button_stays_available_while_a_search_has_no_results(window):
    window.open_history()
    panel = window.history_panel
    QTest.keyClicks(panel.search, "zzzz")
    assert panel.clear_button.isEnabled()

def test_opening_bookmarks_closes_history(window):
    window.open_history()
    window.open_bookmarks()
    assert not window.history_panel.isVisible()
    assert window.bookmarks_panel.isVisible()
    assert window.panel_scrim.isVisible()

def test_changing_the_active_page_closes_the_panel(window):
    window.open_history()
    window.manager.open_page("about:blank")
    assert not window.history_panel.isVisible()
    assert not window.panel_scrim.isVisible()

def test_focusing_the_address_bar_closes_the_panel(window):
    window.open_history()
    window.focus_address_bar()
    assert not window.history_panel.isVisible()

def test_opening_the_map_closes_the_panel(window):
    window.open_history()
    window.open_map()
    assert not window.history_panel.isVisible()
    assert not window.panel_scrim.isVisible()

def test_the_panel_works_over_the_map_and_leaves_it_when_opening(window, pages):
    window.open_map()
    window.open_history()
    assert window.history_panel.isVisible()
    click_row(window.history_panel, 2)
    assert not window.in_map_mode
    assert wait_until(lambda: window.page.title() == "Pagina A")

def test_ctrl_click_over_the_map_leaves_it_too(window):
    window.open_map()
    window.open_history()
    click_row(window.history_panel, 2, CTRL)
    assert not window.in_map_mode
    assert len(window.manager.graph) == 2

def test_escape_over_the_map_keeps_the_map(window):
    window.open_map()
    window.open_history()
    QTest.keyClick(window.history_panel.search, Qt.Key.Key_Escape)
    assert not window.history_panel.isVisible()
    assert window.in_map_mode

def test_dismissing_without_a_panel_does_not_steal_focus(window):
    window.address.setFocus()
    window.dismiss_panels()
    assert window.address.hasFocus()

def test_the_find_bar_closes_when_a_panel_opens(window):
    window.open_find_bar()
    window.open_history()
    assert not window.find_bar.isVisible()

def test_the_panel_can_be_painted(window):
    window.open_history()
    assert not window.history_panel.grab().isNull()
    assert not window.grab().isNull()

def test_hovering_a_row_marks_it(window):
    window.open_history()
    panel = window.history_panel
    center = panel.list.visualItemRect(panel.list.item(1)).center()
    QTest.mouseMove(panel.list.viewport(), center)
    assert wait_until(lambda: panel.list.delegate.hovered_row == 1, 2000)
    QApplication.sendEvent(panel.list, QEvent(QEvent.Type.Leave))
    assert panel.list.delegate.hovered_row == -1

def test_rows_carry_the_full_address_as_tooltip(window, pages):
    window.open_history()
    assert window.history_panel.list.item(1).toolTip() == pages["b"]

def test_enter_in_the_search_opens_the_row_kept_selected_in_the_list(window):
    window.open_history()
    panel = window.history_panel
    QTest.keyClick(panel.search, Qt.Key.Key_Down)
    QTest.keyClick(panel.list, Qt.Key.Key_Down)
    panel.search.setFocus()
    QTest.keyClick(panel.search, Qt.Key.Key_Return)
    assert wait_until(lambda: window.page.title() == "Pagina B")

def test_open_requests_for_unknown_rows_are_ignored(window):
    window.open_history()
    opened = []
    window.history_panel.open_requested.connect(lambda url, new: opened.append(url))
    window.history_panel._on_open_row(9, False)
    window.history_panel._on_open_row(-1, True)
    assert opened == []
    assert window.history_panel.isVisible()

def test_clearing_announces_the_removal(window):
    window.open_history()
    panel = window.history_panel
    announced = []
    panel.removed.connect(lambda: announced.append(1))
    panel.clear_button.click()
    assert announced == []
    panel.clear_button.click()
    assert announced == [1]

def test_removing_one_announces_it(window):
    window.open_history()
    announced = []
    window.history_panel.removed.connect(lambda: announced.append(1))
    click_remove(window.history_panel, 0)
    assert announced == [1]

class FailingStorage:
    persistent = True

    def __init__(self, fail_reads=False):
        self.fail_reads = fail_reads

    def visits(self, limit=200, query=""):
        if self.fail_reads:
            raise sqlite3.OperationalError("database is locked")
        from guild.core.storage import Visit

        return [Visit(1, "A", "https://a.com", NOW)]

    def delete_visit(self, visit_id):
        raise sqlite3.OperationalError("database is locked")

    def clear_visits(self):
        raise sqlite3.OperationalError("database is locked")

def test_a_failed_removal_keeps_the_row_and_is_logged(app, caplog):
    from guild.ui.history_panel import HistoryPanel

    panel = HistoryPanel(FailingStorage())
    announced = []
    panel.removed.connect(lambda: announced.append(1))
    panel.refresh()
    with caplog.at_level("WARNING", logger="guild.panels"):
        panel._on_remove_row(0)
    assert titles(panel) == ["A"]
    assert announced == []
    assert "remover o item" in caplog.text

def test_a_failed_read_shows_an_empty_list_and_is_logged(app, caplog):
    from guild.ui.history_panel import HistoryPanel

    panel = HistoryPanel(FailingStorage(fail_reads=True))
    with caplog.at_level("WARNING", logger="guild.panels"):
        panel.refresh()
    assert panel.rows == []
    assert "ler a lista" in caplog.text

def test_a_failed_read_after_a_removal_is_survived(app, caplog):
    from guild.ui.history_panel import HistoryPanel

    class Once(FailingStorage):
        def delete_visit(self, visit_id):
            self.fail_reads = True

    panel = HistoryPanel(Once())
    panel.refresh()
    with caplog.at_level("WARNING", logger="guild.panels"):
        panel._on_remove_row(0)
    assert panel.rows == []

def test_a_failed_clear_is_logged_and_keeps_the_rows(app, caplog):
    from guild.ui.history_panel import HistoryPanel

    panel = HistoryPanel(FailingStorage())
    announced = []
    panel.removed.connect(lambda: announced.append(1))
    panel.refresh()
    panel.clear_button.click()
    with caplog.at_level("WARNING", logger="guild.panels"):
        panel.clear_button.click()
    assert titles(panel) == ["A"]
    assert announced == []
    assert not panel.confirming
    assert "limpar o histórico" in caplog.text
