import logging
import sqlite3
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QFocusEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from shiboken6 import delete as delete_qobject
from guild.core.recent_searches import MAX_LENGTH, SHOWN
from guild.core.storage import NullStorage, Storage
from guild.ui.address_suggestions import ROW_HEIGHT
from guild.ui.browser_profile import create_private_profile
from guild.ui.main_window import MainWindow
from tests.helpers import make_page, show_and_settle, wait_until

CTRL = Qt.KeyboardModifier.ControlModifier
RECENT = ["python.org", "gatos pretos", "github.com", "Notícias de hoje", "gnome.org", "google.com", "rust-lang.org"]

@pytest.fixture
def storage():
    db = Storage()
    for number, text in enumerate(RECENT):
        db.add_typed(text, when=1000 - number)
    yield db
    db.close()

@pytest.fixture
def pages(tmp_path):
    return {name: make_page(tmp_path, f"{name}.html", f"Pagina {name.upper()}") for name in "abc"}

@pytest.fixture
def make_window(app, storage):
    made = []

    def make(url="about:blank", private=False, store=None):
        profile = create_private_profile()
        window = MainWindow(start_url=url, profile=profile, storage=store or storage, private=private)
        made.append((window, profile))
        show_and_settle(window)
        if url != "about:blank":
            wait_until(lambda: not window.manager.is_loading(window.manager.current_id))
        window.address.clearFocus()
        QTest.qWait(30)
        return window

    yield make
    for window, profile in made:
        window.close()
        delete_qobject(window)
        QTest.qWait(150)
        delete_qobject(profile)
    QTest.qWait(100)

def type_text(window, text):
    QTest.keyClicks(window.address, text)
    QTest.qWait(20)

def press(window, key, modifiers=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(window.address, key, modifiers)
    QTest.qWait(20)

def current_url(window):
    return window.view.url().toString()

def test_there_is_no_list_until_the_address_bar_is_used(make_window):
    window = make_window()
    assert not window.suggestions.isVisible()

def test_focusing_an_empty_address_bar_shows_the_five_most_recent(make_window):
    window = make_window()
    window.focus_address_bar()
    QTest.qWait(30)
    assert window.suggestions.isVisible()
    assert window.suggestions.entries == RECENT[:SHOWN]
    assert window.suggestions.current_row == -1

def test_focusing_an_address_bar_that_shows_a_page_address_lists_nothing(make_window, storage, pages):
    storage.add_typed(pages["a"], when=5000)
    window = make_window(pages["a"])
    window.focus_address_bar()
    QTest.qWait(30)
    assert window.address.text() == pages["a"]
    assert not window.suggestions.isVisible()

def test_clicking_into_the_empty_bar_shows_the_list(make_window):
    window = make_window()
    QTest.mouseClick(window.address, Qt.MouseButton.LeftButton, pos=QPoint(20, window.address.height() // 2))
    QTest.qWait(30)
    assert window.suggestions.isVisible()

def test_getting_the_window_back_does_not_pop_the_list_up_again(make_window):
    window = make_window()
    for reason in (Qt.FocusReason.ActiveWindowFocusReason, Qt.FocusReason.PopupFocusReason):
        QApplication.sendEvent(window.address, QFocusEvent(QEvent.Type.FocusIn, reason))
        assert not window.suggestions.isVisible()
    for reason in (Qt.FocusReason.ShortcutFocusReason, Qt.FocusReason.MouseFocusReason, Qt.FocusReason.TabFocusReason):
        window.suggestions.hide()
        QApplication.sendEvent(window.address, QFocusEvent(QEvent.Type.FocusIn, reason))
        assert window.suggestions.isVisible()

def test_the_list_filters_while_typing(make_window):
    window = make_window()
    window.focus_address_bar()
    type_text(window, "g")
    assert window.suggestions.entries == ["gatos pretos", "github.com", "gnome.org", "google.com"]
    type_text(window, "o")
    assert window.suggestions.entries == ["google.com"]

def test_typing_go_offers_the_site_typed_before(make_window, storage):
    storage.clear_typed()
    storage.add_typed("google.com")
    window = make_window()
    window.focus_address_bar()
    type_text(window, "go")
    assert window.suggestions.isVisible()
    assert window.suggestions.entries == ["google.com"]

def test_no_match_hides_the_list_and_deleting_brings_it_back(make_window):
    window = make_window()
    window.focus_address_bar()
    type_text(window, "zzz")
    assert not window.suggestions.isVisible()
    for _ in range(3):
        press(window, Qt.Key.Key_Backspace)
    assert window.address.text() == ""
    assert window.suggestions.isVisible()
    assert window.suggestions.entries == RECENT[:SHOWN]

def test_the_match_ignores_case_and_accents(make_window):
    window = make_window()
    window.focus_address_bar()
    type_text(window, "NOTI")
    assert window.suggestions.entries == ["Notícias de hoje"]

def test_a_later_word_of_a_search_matches_but_the_middle_of_an_address_does_not(make_window):
    window = make_window()
    window.focus_address_bar()
    type_text(window, "pre")
    assert window.suggestions.entries == ["gatos pretos"]
    window.address.clear()
    type_text(window, "org")
    assert not window.suggestions.isVisible()

def test_typing_over_the_selected_page_address_filters_on_what_was_typed(make_window, pages):
    window = make_window(pages["a"])
    window.focus_address_bar()
    type_text(window, "go")
    assert window.suggestions.entries == ["google.com"]

def test_the_list_sits_right_under_the_address_field_with_the_same_width(make_window):
    window = make_window()
    window.focus_address_bar()
    QTest.qWait(30)
    field = window.address_field
    top_left = field.mapTo(window._body, QPoint(0, 0))
    card = window.suggestions
    assert card.x() + card._pad == top_left.x()
    assert card.width() - card._pad * 2 == field.width()
    gap = card.y() + card._pad - (top_left.y() + field.height())
    assert 0 <= gap <= 6
    assert card.height() >= ROW_HEIGHT * SHOWN
    assert window._body.rect().contains(card.geometry().adjusted(card._pad, card._pad, -card._pad, -card._pad))

def test_the_list_follows_the_field_when_the_window_is_resized(make_window):
    window = make_window()
    window.focus_address_bar()
    QTest.qWait(30)
    before = window.suggestions.width()
    window.resize(window.width() - 200, window.height())
    QTest.qWait(150)
    assert window.suggestions.isVisible()
    assert window.suggestions.width() == before - 200
    assert window.suggestions.width() - window.suggestions._pad * 2 == window.address_field.width()

def test_the_list_is_above_the_page_content(make_window):
    window = make_window()
    window.focus_address_bar()
    siblings = window._body.children()
    assert siblings.index(window.suggestions) > siblings.index(window.panel_scrim)

def test_down_highlights_and_enter_goes_to_the_highlighted_entry(make_window, storage, pages):
    storage.add_typed(pages["b"], when=2000)
    window = make_window()
    window.focus_address_bar()
    type_text(window, "file")
    press(window, Qt.Key.Key_Down)
    assert window.suggestions.current_text() == pages["b"]
    press(window, Qt.Key.Key_Return)
    assert wait_until(lambda: current_url(window) == pages["b"])
    assert not window.suggestions.isVisible()
    assert storage.typed()[0] == pages["b"]

def test_up_from_nothing_picks_the_last_entry(make_window, storage, pages):
    storage.add_typed(pages["a"], when=3000)
    storage.add_typed(pages["b"], when=2000)
    window = make_window()
    window.focus_address_bar()
    type_text(window, "file")
    press(window, Qt.Key.Key_Up)
    assert window.suggestions.current_text() == pages["b"]
    press(window, Qt.Key.Key_Return)
    assert wait_until(lambda: current_url(window) == pages["b"])

def test_arrow_keys_do_not_change_the_text_in_the_field(make_window):
    window = make_window()
    window.focus_address_bar()
    type_text(window, "g")
    press(window, Qt.Key.Key_Down)
    press(window, Qt.Key.Key_Down)
    assert window.address.text() == "g"

def test_enter_without_a_highlight_goes_to_what_was_typed_and_records_it(make_window, storage, pages):
    window = make_window()
    window.focus_address_bar()
    window.address.setText(pages["c"])
    window.address.textEdited.emit(pages["c"])
    press(window, Qt.Key.Key_Return)
    assert wait_until(lambda: current_url(window) == pages["c"])
    assert storage.typed()[0] == pages["c"]
    assert not window.suggestions.isVisible()

def test_what_is_recorded_is_exactly_what_was_typed(make_window, storage, monkeypatch):
    window = make_window()
    sent = []
    monkeypatch.setattr(window, "navigate", sent.append)
    window.focus_address_bar()
    type_text(window, "  Gatos Pretos  ")
    press(window, Qt.Key.Key_Return)
    assert storage.typed()[0] == "Gatos Pretos"
    assert sent == ["  Gatos Pretos  "]

def test_both_searches_and_addresses_are_recorded(make_window, storage, monkeypatch):
    window = make_window()
    monkeypatch.setattr(window, "navigate", lambda text: None)
    storage.clear_typed()
    for text in ("receita de bolo", "example.com", "http://localhost:8000/x"):
        window.focus_address_bar()
        window.address.setText(text)
        press(window, Qt.Key.Key_Return)
    assert storage.typed() == ["http://localhost:8000/x", "example.com", "receita de bolo"]

def test_typing_the_same_thing_again_moves_it_to_the_top_once(make_window, storage, monkeypatch):
    window = make_window()
    monkeypatch.setattr(window, "navigate", lambda text: None)
    window.address.setText("gnome.org")
    press(window, Qt.Key.Key_Return)
    assert storage.typed()[:2] == ["gnome.org", "python.org"]
    assert storage.typed().count("gnome.org") == 1
    assert len(storage.typed()) == len(RECENT)

def test_blank_text_and_about_blank_are_not_recorded(make_window, storage, monkeypatch):
    window = make_window()
    sent = []
    monkeypatch.setattr(window, "navigate", sent.append)
    before = storage.typed()
    for text in ("", "   ", "about:blank", "ABOUT:BLANK"):
        window.address.setText(text)
        press(window, Qt.Key.Key_Return)
    assert storage.typed() == before

def test_text_that_is_far_too_long_is_not_recorded(make_window, storage, monkeypatch):
    window = make_window()
    monkeypatch.setattr(window, "navigate", lambda text: None)
    before = storage.typed()
    window.address.setText("a" * (MAX_LENGTH + 1))
    press(window, Qt.Key.Key_Return)
    assert storage.typed() == before

def test_clicking_an_entry_goes_to_it_and_records_it_again(make_window, storage, pages):
    storage.add_typed(pages["a"], when=1500)
    window = make_window()
    window.focus_address_bar()
    type_text(window, "file")
    rows = window.suggestions._rows
    QTest.mouseClick(rows, Qt.MouseButton.LeftButton, pos=QPoint(30, ROW_HEIGHT // 2))
    assert wait_until(lambda: current_url(window) == pages["a"])
    assert not window.suggestions.isVisible()
    assert storage.typed()[0] == pages["a"]

def test_the_field_keeps_the_focus_while_the_list_is_clicked(make_window, storage, monkeypatch):
    window = make_window()
    monkeypatch.setattr(window, "navigate", lambda text: None)
    window.focus_address_bar()
    rows = window.suggestions._rows
    seen = []
    window.address.focus_changed.connect(seen.append)
    QTest.mousePress(rows, Qt.MouseButton.LeftButton, pos=QPoint(30, ROW_HEIGHT // 2))
    assert seen == []

def test_a_click_puts_the_chosen_text_in_the_field_before_navigating(make_window, monkeypatch):
    window = make_window()
    sent = []
    monkeypatch.setattr(window, "navigate", lambda text: sent.append((text, window.address.text())))
    window.focus_address_bar()
    QTest.mouseClick(window.suggestions._rows, Qt.MouseButton.LeftButton, pos=QPoint(30, ROW_HEIGHT * 2 + 5))
    assert sent == [("github.com", "github.com")]

def test_escape_closes_the_list_first_and_only_then_restores_the_address(make_window, pages):
    window = make_window(pages["a"])
    window.focus_address_bar()
    type_text(window, "go")
    assert window.suggestions.isVisible()
    press(window, Qt.Key.Key_Escape)
    assert not window.suggestions.isVisible()
    assert window.address.text() == "go"
    press(window, Qt.Key.Key_Escape)
    assert window.address.text() == pages["a"]

def test_down_brings_the_list_back_after_escape_when_the_user_was_typing(make_window):
    window = make_window()
    window.focus_address_bar()
    type_text(window, "g")
    press(window, Qt.Key.Key_Escape)
    assert not window.suggestions.isVisible()
    press(window, Qt.Key.Key_Down)
    assert window.suggestions.isVisible()
    assert window.suggestions.entries[0] == "gatos pretos"

def test_down_over_an_untouched_page_address_shows_nothing(make_window, storage, pages):
    storage.add_typed(pages["a"], when=5000)
    window = make_window(pages["a"])
    window.focus_address_bar()
    press(window, Qt.Key.Key_Down)
    press(window, Qt.Key.Key_Up)
    assert not window.suggestions.isVisible()
    assert window.address.text() == pages["a"]

def test_up_and_down_do_nothing_when_nothing_matches(make_window):
    window = make_window()
    window.focus_address_bar()
    type_text(window, "zzz")
    press(window, Qt.Key.Key_Down)
    press(window, Qt.Key.Key_Up)
    assert not window.suggestions.isVisible()

def test_losing_the_focus_hides_the_list(make_window):
    window = make_window()
    window.focus_address_bar()
    assert window.suggestions.isVisible()
    window.view.setFocus()
    QTest.qWait(30)
    assert not window.suggestions.isVisible()

@pytest.mark.parametrize("opener", ["open_map", "open_history", "open_bookmarks", "open_settings_dialog", "open_clear_data_dialog"])
def test_opening_something_else_hides_the_list(make_window, opener):
    window = make_window()
    window.focus_address_bar()
    assert window.suggestions.isVisible()
    getattr(window, opener)()
    QTest.qWait(30)
    assert not window.suggestions.isVisible()

def test_opening_the_find_bar_hides_the_list(make_window, pages):
    window = make_window(pages["a"])
    window.focus_address_bar()
    type_text(window, "go")
    assert window.suggestions.isVisible()
    window.open_find_bar()
    QTest.qWait(30)
    assert not window.suggestions.isVisible()

def test_switching_to_another_page_hides_the_list(make_window, pages):
    window = make_window(pages["a"])
    window.focus_address_bar()
    type_text(window, "go")
    assert window.suggestions.isVisible()
    window.manager.open_page(pages["b"])
    QTest.qWait(100)
    assert not window.suggestions.isVisible()

def test_pressing_ctrl_l_again_reopens_it_on_an_empty_bar(make_window):
    window = make_window()
    window.focus_address_bar()
    window.view.setFocus()
    QTest.qWait(30)
    assert not window.suggestions.isVisible()
    window.focus_address_bar()
    QTest.qWait(30)
    assert window.suggestions.isVisible()

def test_a_private_window_neither_shows_nor_records_anything(make_window, storage, monkeypatch):
    window = make_window(private=True)
    monkeypatch.setattr(window, "navigate", lambda text: None)
    window.focus_address_bar()
    QTest.qWait(30)
    assert not window.suggestions.isVisible()
    type_text(window, "g")
    assert not window.suggestions.isVisible()
    window.address.clear()
    type_text(window, "segredo")
    press(window, Qt.Key.Key_Return)
    assert "segredo" not in storage.typed()
    assert len(storage.typed()) == len(RECENT)

def test_what_is_typed_in_a_private_window_does_not_show_in_a_normal_one(make_window, storage, monkeypatch):
    private = make_window(private=True)
    monkeypatch.setattr(private, "navigate", lambda text: None)
    private.address.setText("segredo.example")
    press(private, Qt.Key.Key_Return)
    normal = make_window()
    normal.focus_address_bar()
    type_text(normal, "seg")
    assert not normal.suggestions.isVisible()

def test_two_normal_windows_share_the_recent_searches(make_window, storage, monkeypatch):
    first = make_window()
    monkeypatch.setattr(first, "navigate", lambda text: None)
    first.address.setText("compartilhado.example")
    press(first, Qt.Key.Key_Return)
    second = make_window()
    second.focus_address_bar()
    QTest.qWait(30)
    assert second.suggestions.entries[0] == "compartilhado.example"

def test_a_window_without_a_working_database_shows_and_records_nothing(make_window, monkeypatch):
    window = make_window(store=NullStorage())
    window.focus_address_bar()
    QTest.qWait(30)
    assert not window.suggestions.isVisible()
    window.address.setText("x.example")
    monkeypatch.setattr(window, "navigate", lambda text: None)
    press(window, Qt.Key.Key_Return)
    assert window._storage.typed() == []

def test_a_start_page_search_is_not_recorded(make_window, storage, monkeypatch):
    window = make_window()
    node = window.manager.current_id
    loads = []
    monkeypatch.setattr(window.manager.view_of(node), "load", loads.append)
    window._on_start_search(node, "gatos engraçados")
    assert len(loads) == 1
    assert "gatos engraçados" not in storage.typed()
    assert len(storage.typed()) == len(RECENT)

def test_clearing_browsing_data_forgets_the_recent_searches(make_window, storage):
    window = make_window()
    window.open_clear_data_dialog()
    window.clear_dialog.confirm_button.click()
    assert storage.typed() == []
    window.clear_dialog.cancel_button.click()
    window.focus_address_bar()
    QTest.qWait(30)
    assert not window.suggestions.isVisible()

def test_cancelling_the_clear_dialog_keeps_them(make_window, storage):
    window = make_window()
    window.open_clear_data_dialog()
    window.clear_dialog.cancel_button.click()
    assert storage.typed() == RECENT

def test_clearing_only_the_visit_history_does_not_touch_the_recent_searches(make_window, storage):
    storage.add_visit("https://a.com", "A")
    window = make_window()
    window.open_history()
    panel = window.history_panel
    panel.clear_button.click()
    panel.clear_button.click()
    assert storage.visits() == []
    assert storage.typed() == RECENT

def test_a_database_error_while_listing_hides_the_list_and_logs(make_window, storage, monkeypatch, caplog):
    window = make_window()

    def broken():
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(storage, "typed", broken)
    with caplog.at_level(logging.WARNING, logger="guild.window"):
        window.focus_address_bar()
        type_text(window, "g")
    assert not window.suggestions.isVisible()
    assert "pesquisas recentes" in caplog.text

def test_a_database_error_while_recording_does_not_stop_the_navigation(make_window, storage, monkeypatch, caplog):
    window = make_window()
    sent = []
    monkeypatch.setattr(window, "navigate", sent.append)

    def broken(text, when=None):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(storage, "add_typed", broken)
    window.address.setText("gnome.org")
    with caplog.at_level(logging.WARNING, logger="guild.window"):
        press(window, Qt.Key.Key_Return)
    assert sent == ["gnome.org"]
    assert "pesquisa recente" in caplog.text

def test_submitting_closes_the_list_even_before_the_page_takes_the_focus(make_window, monkeypatch):
    window = make_window()
    monkeypatch.setattr(window, "navigate", lambda text: None)
    window.focus_address_bar()
    press(window, Qt.Key.Key_Down)
    assert window.suggestions.isVisible()
    press(window, Qt.Key.Key_Return)
    assert not window.suggestions.isVisible()
    window.address.clear()
    window.address.clearFocus()
    window.focus_address_bar()
    assert window.suggestions.isVisible()
    QTest.mouseClick(window.suggestions._rows, Qt.MouseButton.LeftButton, pos=QPoint(30, 10))
    assert not window.suggestions.isVisible()

def test_closing_the_panels_also_closes_the_list(make_window):
    window = make_window()
    window.focus_address_bar()
    assert window.suggestions.isVisible()
    window.close_panels()
    assert not window.suggestions.isVisible()

def test_the_start_page_still_shows_when_typing_about_blank(make_window, storage):
    window = make_window()
    window.address.setText("about:blank")
    press(window, Qt.Key.Key_Return)
    assert not window.suggestions.isVisible()

def test_ctrl_l_shortcut_opens_the_list(make_window):
    window = make_window()
    window.view.setFocus()
    QTest.keyClick(window, Qt.Key.Key_L, CTRL)
    QTest.qWait(50)
    assert window.suggestions.isVisible()
