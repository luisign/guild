import time
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from guild.core.storage import NullStorage, Storage
from guild.ui import icons, theme
from guild.ui.main_window import MainWindow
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
def window(app, storage):
    win = MainWindow(storage=storage)
    show_and_settle(win)
    yield win
    win.close()

def load(window, url, title):
    window.navigate(url)
    assert wait_until(lambda: window.page.title() == title)
    assert wait_until(lambda: window.page.url().toString() == url)

def icon_pixels(button):
    return button.icon().pixmap(18, 18).toImage()

def test_the_star_starts_disabled_on_a_blank_page(window):
    assert not window.star_button.isEnabled()
    assert not window.current_page_bookmarked

def test_the_star_enables_on_a_real_page(window, pages):
    load(window, pages["a"], "Pagina A")
    assert wait_until(lambda: window.star_button.isEnabled())
    assert window.star_button.toolTip() == "Adicionar aos favoritos (Ctrl+D)"

def test_clicking_the_star_adds_and_removes(window, storage, pages):
    load(window, pages["a"], "Pagina A")
    assert wait_until(lambda: window.star_button.isEnabled())
    window.star_button.click()
    assert storage.is_bookmarked(pages["a"])
    assert window.current_page_bookmarked
    assert window.star_button.toolTip() == "Remover dos favoritos (Ctrl+D)"
    assert [b.title for b in storage.bookmarks()] == ["Pagina A"]
    window.star_button.click()
    assert not storage.is_bookmarked(pages["a"])
    assert not window.current_page_bookmarked
    assert window.star_button.toolTip() == "Adicionar aos favoritos (Ctrl+D)"

def test_the_filled_star_differs_from_the_outline(window, pages):
    load(window, pages["a"], "Pagina A")
    assert wait_until(lambda: window.star_button.isEnabled())
    outline = icon_pixels(window.star_button)
    window.toggle_bookmark()
    filled = icon_pixels(window.star_button)
    assert outline != filled
    center = filled.pixelColor(filled.width() // 2, filled.height() // 2)
    assert center.alpha() > 200
    window.toggle_bookmark()
    assert icon_pixels(window.star_button) == outline

def test_ctrl_d_toggles(window, storage, pages):
    load(window, pages["a"], "Pagina A")
    window.shortcuts["Ctrl+D"].activated.emit()
    assert storage.is_bookmarked(pages["a"])
    window.shortcuts["Ctrl+D"].activated.emit()
    assert not storage.is_bookmarked(pages["a"])

def test_a_real_ctrl_d_press_toggles(window, storage, pages):
    load(window, pages["a"], "Pagina A")
    QTest.keyClick(window.view, Qt.Key.Key_D, CTRL)
    assert wait_until(lambda: storage.is_bookmarked(pages["a"]))

def test_ctrl_d_on_a_blank_page_does_nothing(window, storage):
    window.toggle_bookmark()
    assert storage.bookmarks() == []

def test_the_star_follows_navigation(window, storage, pages):
    load(window, pages["a"], "Pagina A")
    window.toggle_bookmark()
    load(window, pages["b"], "Pagina B")
    assert wait_until(lambda: not window.current_page_bookmarked)
    window.view.back()
    assert wait_until(lambda: window.current_page_bookmarked)

def test_the_star_follows_the_active_page(window, storage, pages):
    load(window, pages["a"], "Pagina A")
    first = window.manager.current_id
    window.toggle_bookmark()
    window.new_page()
    assert not window.star_button.isEnabled()
    assert not window.current_page_bookmarked
    window.manager.activate(first)
    assert window.current_page_bookmarked
    assert window.star_button.isEnabled()

def test_two_pages_with_the_same_address_share_the_bookmark(window, storage, pages):
    load(window, pages["a"], "Pagina A")
    window.toggle_bookmark()
    window.manager.open_page(pages["a"])
    assert wait_until(lambda: window.page.title() == "Pagina A")
    assert wait_until(lambda: window.current_page_bookmarked)
    window.toggle_bookmark()
    assert storage.bookmarks() == []

def test_a_title_equal_to_the_address_is_saved_as_empty(window, storage, pages):
    load(window, pages["a"], "Pagina A")
    window.view.title = lambda: pages["a"]
    window.toggle_bookmark()
    assert [(b.url, b.title) for b in storage.bookmarks()] == [(pages["a"], "")]

def test_the_page_title_is_saved_when_it_differs_from_the_address(window, storage, pages):
    load(window, pages["a"], "Pagina A")
    window.toggle_bookmark()
    assert [(b.url, b.title) for b in storage.bookmarks()] == [(pages["a"], "Pagina A")]

def test_the_star_works_while_the_map_is_open(window, storage, pages):
    load(window, pages["a"], "Pagina A")
    window.open_map()
    assert window.star_button.isEnabled()
    window.toggle_bookmark()
    assert storage.is_bookmarked(pages["a"])

def test_without_storage_the_star_is_disabled_and_says_why(app, pages):
    win = MainWindow(storage=NullStorage())
    show_and_settle(win)
    try:
        load(win, pages["a"], "Pagina A")
        assert not win.star_button.isEnabled()
        assert "indisponíveis" in win.star_button.toolTip()
        win.toggle_bookmark()
        assert not win.current_page_bookmarked
    finally:
        win.close()

def test_activating_the_window_refreshes_the_star(window, storage, pages):
    load(window, pages["a"], "Pagina A")
    assert not window.current_page_bookmarked
    storage.add_bookmark(pages["a"], "Pagina A")
    window.activateWindow()
    assert wait_until(window.isActiveWindow, 3000)
    QApplication.sendEvent(window, QEvent(QEvent.Type.ActivationChange))
    assert window.current_page_bookmarked

def test_panel_lists_newest_first_with_title_and_address(window, storage, pages):
    storage.add_bookmark(pages["a"], "Pagina A", when=NOW - 30)
    storage.add_bookmark(pages["b"], "", when=NOW - 20)
    storage.add_bookmark(pages["c"], "Pagina C", when=NOW - 10)
    window.shortcuts["Ctrl+Shift+O"].activated.emit()
    panel = window.bookmarks_panel
    assert panel.isVisible() and panel.search.hasFocus()
    assert [(r.title, r.subtitle) for r in panel.rows] == [
        ("Pagina C", pages["c"]),
        (pages["b"], pages["b"]),
        ("Pagina A", pages["a"]),
    ]
    assert panel.heading_label.text() == "Favoritos"

def test_ctrl_shift_o_toggles_and_the_real_key_works(window):
    QTest.keyClick(window.view, Qt.Key.Key_O, CTRL | Qt.KeyboardModifier.ShiftModifier)
    assert wait_until(lambda: window.bookmarks_panel.isVisible())
    window.shortcuts["Ctrl+Shift+O"].activated.emit()
    assert not window.bookmarks_panel.isVisible()
    assert not window.panel_scrim.isVisible()

def test_the_menu_entry_opens_the_panel(window):
    action = next(a for a in window.menu_button.menu().actions() if a.text().startswith("Favoritos"))
    assert action.isEnabled()
    action.trigger()
    assert wait_until(lambda: window.bookmarks_panel.isVisible())

def test_the_empty_panel_explains_how_to_add(window):
    window.open_bookmarks()
    panel = window.bookmarks_panel
    assert panel.empty_label.isVisible()
    assert "Ctrl+D" in panel.empty_label.text()

def test_search_matches_title_and_address(window, storage, pages):
    storage.add_bookmark(pages["a"], "Receitas de bolo")
    storage.add_bookmark(pages["b"], "Manual da bicicleta")
    window.open_bookmarks()
    panel = window.bookmarks_panel
    QTest.keyClicks(panel.search, "bolo")
    assert [r.title for r in panel.rows] == ["Receitas de bolo"]
    panel.search.clear()
    QTest.keyClicks(panel.search, "b.html")
    assert [r.title for r in panel.rows] == ["Manual da bicicleta"]
    panel.search.clear()
    QTest.keyClicks(panel.search, "xyz")
    assert panel.rows == []
    assert panel.empty_label.text() == "Nenhum resultado para a pesquisa."

def test_removing_from_the_panel_updates_the_star_at_once(window, storage, pages):
    load(window, pages["a"], "Pagina A")
    window.toggle_bookmark()
    assert window.current_page_bookmarked
    window.open_bookmarks()
    panel = window.bookmarks_panel
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, panel.list.remove_zone(0).center())
    assert storage.bookmarks() == []
    assert not window.current_page_bookmarked
    assert window.star_button.toolTip() == "Adicionar aos favoritos (Ctrl+D)"

def test_the_panel_has_no_clear_all_button(window):
    assert not hasattr(window.bookmarks_panel, "clear_button")

def test_the_star_refreshes_the_open_panel(window, storage, pages):
    load(window, pages["a"], "Pagina A")
    window.open_bookmarks()
    window.toggle_bookmark()
    assert [r.title for r in window.bookmarks_panel.rows] == ["Pagina A"]
    window.toggle_bookmark()
    assert window.bookmarks_panel.rows == []

def test_clicking_a_favorite_opens_it_here(window, storage, pages):
    storage.add_bookmark(pages["b"], "Pagina B")
    window.open_bookmarks()
    panel = window.bookmarks_panel
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, panel.list.visualItemRect(panel.list.item(0)).center())
    assert not panel.isVisible()
    assert wait_until(lambda: window.page.title() == "Pagina B")
    assert len(window.manager.graph) == 1

def test_ctrl_clicking_a_favorite_opens_a_new_page(window, storage, pages):
    storage.add_bookmark(pages["b"], "Pagina B")
    window.open_bookmarks()
    panel = window.bookmarks_panel
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, CTRL, panel.list.visualItemRect(panel.list.item(0)).center())
    assert len(window.manager.graph) == 2
    assert wait_until(lambda: window.page.title() == "Pagina B")

def test_opening_a_favorite_updates_the_star(window, storage, pages):
    storage.add_bookmark(pages["b"], "Pagina B")
    window.open_bookmarks()
    QTest.keyClick(window.bookmarks_panel.search, Qt.Key.Key_Return)
    assert wait_until(lambda: window.page.title() == "Pagina B")
    assert wait_until(lambda: window.current_page_bookmarked)

def test_the_filled_star_icon_exists_in_the_icon_set():
    assert "star_filled" in icons.NAMES
    pixmap = icons.pixmap("star_filled", theme.PALETTE["accent"], 18)
    assert isinstance(pixmap, QPixmap) and not pixmap.isNull()
