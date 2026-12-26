import time
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QSignalSpy, QTest

from guild.core.map_collections import MAX_COLLECTIONS, MAX_NAME_LENGTH
from guild.core.session import SessionPage, SessionSnapshot
from guild.core.storage import NullStorage, Storage
from guild.i18n import tr
from guild.ui.collection_name_dialog import MAX_WIDTH as NAME_MAX_WIDTH
from guild.ui.collection_name_dialog import MIN_WIDTH as NAME_MIN_WIDTH
from guild.ui.collection_name_dialog import CollectionNameDialog
from guild.ui.collections_menu import WIDTH, CollectionsMenu
from guild.ui.collections_panel import CONFIRM_TIMEOUT_MS, CollectionsPanel, pages_label
from guild.ui.map_choice_dialog import ASK, NOTICE, MapChoiceDialog

NOW = int(time.time())
ENTER = Qt.Key.Key_Return

def snap(count=1):
    pages = tuple(
        SessionPage(i, None if i == 1 else 1, f"https://a{i}.com", f"P{i}", float(i), float(i), i)
        for i in range(1, count + 1)
    )
    return SessionSnapshot(pages, 1)

@pytest.fixture
def name_dialog(app):
    dialog = CollectionNameDialog()
    dialog.prepare("Salvar mapa", "Salvar", "")
    dialog.fit_to(400)
    dialog.show()
    yield dialog
    dialog.deleteLater()

@pytest.fixture
def choice(app):
    dialog = MapChoiceDialog()
    dialog.fit_to(460)
    dialog.show()
    yield dialog
    dialog.deleteLater()

@pytest.fixture
def menu(app):
    widget = CollectionsMenu()
    widget.show_state(None, False, 0, True)
    widget.show()
    yield widget
    widget.deleteLater()

@pytest.fixture
def storage():
    store = Storage(":memory:")
    yield store
    store.close()

@pytest.fixture
def panel(app, storage):
    storage.save_collection("Pesquisa", snap(3), when=NOW - 100)
    storage.save_collection("Compras", snap(1), when=NOW - 50)
    widget = CollectionsPanel(storage)
    widget.resize(460, 440)
    widget.open_panel()
    widget.show()
    QTest.qWait(50)
    yield widget
    widget.deleteLater()

def click_zone(panel, zone):
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, zone.center())

def click_remove(panel, row):
    click_zone(panel, panel.list.remove_zone(row))

def click_edit(panel, row):
    click_zone(panel, panel.list.edit_zone(row))

def titles(panel):
    return [row.title for row in panel.rows]

def subtitles(panel):
    return [row.subtitle for row in panel.rows]

def test_the_name_dialog_starts_with_the_confirm_button_off_and_no_error(name_dialog):
    assert not name_dialog.confirm_button.isEnabled()
    assert name_dialog.error.text() == ""
    assert name_dialog.name == ""

def test_a_name_turns_the_confirm_button_on_and_blanks_turn_it_off(name_dialog):
    name_dialog.field.setText("Pesquisa")
    assert name_dialog.confirm_button.isEnabled()
    name_dialog.field.setText("   ")
    assert not name_dialog.confirm_button.isEnabled()

def test_the_name_is_cleaned_when_confirmed(name_dialog):
    spy = QSignalSpy(name_dialog.confirmed)
    name_dialog.field.setText("  Meu    mapa  ")
    name_dialog.confirm_button.click()
    assert spy.count() == 1
    assert spy.at(0) == ["Meu mapa"]

def test_a_taken_name_shows_the_error_and_blocks_confirming(name_dialog):
    name_dialog.prepare("Salvar mapa", "Salvar", "", {"pesquisa tcc"})
    name_dialog.field.setText("PESQUISA  TCC")
    assert name_dialog.error.text() == tr("collections.error.taken")
    assert not name_dialog.confirm_button.isEnabled()
    name_dialog.field.setText("Pesquisa TCC 2")
    assert name_dialog.error.text() == ""
    assert name_dialog.confirm_button.isEnabled()

def test_accents_do_not_dodge_the_taken_check(name_dialog):
    name_dialog.prepare("Salvar mapa", "Salvar", "", {"colecao"})
    name_dialog.field.setText("Coleção")
    assert not name_dialog.confirm_button.isEnabled()

def test_preparing_resets_the_error_and_the_texts(name_dialog):
    name_dialog.show_error("Algo deu errado")
    name_dialog.prepare("Renomear coleção", "Renomear", "Antigo")
    assert name_dialog.title.text() == "Renomear coleção"
    assert name_dialog.confirm_button.text() == "Renomear"
    assert name_dialog.field.text() == "Antigo"
    assert name_dialog.error.text() == ""
    assert name_dialog.confirm_button.isEnabled()

def test_a_server_error_shows_and_typing_clears_it(name_dialog):
    name_dialog.field.setText("Mapa")
    name_dialog.show_error("Algo deu errado")
    assert name_dialog.error.text() == "Algo deu errado"
    assert not name_dialog.confirm_button.isEnabled()
    name_dialog.field.setText("Mapa 2")
    assert name_dialog.error.text() == ""
    assert name_dialog.confirm_button.isEnabled()

def test_the_field_does_not_take_more_than_the_limit(name_dialog):
    assert name_dialog.field.maxLength() == MAX_NAME_LENGTH
    name_dialog.field.clear()
    QTest.keyClicks(name_dialog.field, "x" * (MAX_NAME_LENGTH + 10))
    assert len(name_dialog.field.text()) == MAX_NAME_LENGTH

def test_enter_confirms_only_when_the_name_is_acceptable(name_dialog):
    spy = QSignalSpy(name_dialog.confirmed)
    name_dialog.field.setFocus()
    QTest.keyClick(name_dialog.field, ENTER)
    assert spy.count() == 0
    name_dialog.field.setText("Mapa")
    QTest.keyClick(name_dialog.field, ENTER)
    assert spy.count() == 1

def test_enter_on_the_cancel_button_dismisses_instead_of_confirming(name_dialog):
    confirmed, dismissed = QSignalSpy(name_dialog.confirmed), QSignalSpy(name_dialog.dismissed)
    name_dialog.field.setText("Mapa")
    name_dialog.cancel_button.setFocus()
    QTest.keyClick(name_dialog.cancel_button, ENTER)
    assert dismissed.count() == 1 and confirmed.count() == 0

def test_escape_dismisses_the_name_dialog(name_dialog):
    dismissed = QSignalSpy(name_dialog.dismissed)
    QTest.keyClick(name_dialog.field, Qt.Key.Key_Escape)
    assert dismissed.count() == 1

def test_the_cancel_button_dismisses(name_dialog):
    dismissed = QSignalSpy(name_dialog.dismissed)
    name_dialog.cancel_button.click()
    assert dismissed.count() == 1

def test_the_name_dialog_focuses_the_field_and_selects_the_old_name(name_dialog):
    name_dialog.prepare("Renomear", "Renomear", "Antigo")
    name_dialog.focus_default()
    assert name_dialog.field.hasFocus() or not name_dialog.isActiveWindow()
    assert name_dialog.field.selectedText() == "Antigo"

def test_the_name_dialog_width_is_clamped_and_everything_fits_inside(name_dialog):
    for available in (100, 350, 5000):
        name_dialog.fit_to(available)
        assert NAME_MIN_WIDTH <= name_dialog.width() <= NAME_MAX_WIDTH
        inner = name_dialog.contentsRect()
        for child in (name_dialog.title, name_dialog.field, name_dialog.error, name_dialog.confirm_button):
            assert inner.contains(child.geometry().adjusted(0, 0, -1, -1)), child.objectName()

def test_the_choice_dialog_in_ask_mode_has_three_buttons(choice):
    choice.show_ask("Salvar antes?", "Corpo da pergunta", "Salvar mapa")
    assert choice.state == ASK
    assert choice.title.text() == "Salvar antes?"
    assert choice.body.text() == "Corpo da pergunta"
    assert choice.cancel_button.text() == tr("collections.cancel")
    assert choice.discard_button.text() == tr("collections.discard")
    assert choice.save_button.text() == "Salvar mapa"
    assert all(b.isVisibleTo(choice) for b in (choice.cancel_button, choice.discard_button, choice.save_button))

def test_the_choice_dialog_in_notice_mode_only_offers_to_close(choice):
    choice.show_notice("Cheias", "Exclua uma.")
    assert choice.state == NOTICE
    assert choice.cancel_button.text() == tr("collections.close")
    assert choice.cancel_button.isVisibleTo(choice)
    assert not choice.discard_button.isVisibleTo(choice)
    assert not choice.save_button.isVisibleTo(choice)

def test_going_back_to_ask_mode_restores_the_buttons_and_the_cancel_text(choice):
    choice.show_notice("Cheias", "Exclua uma.")
    choice.show_ask("T", "B", "Salvar")
    assert choice.cancel_button.text() == tr("collections.cancel")
    assert choice.discard_button.isVisibleTo(choice) and choice.save_button.isVisibleTo(choice)

def test_the_choice_buttons_emit_their_signals(choice):
    choice.show_ask("T", "B", "Salvar")
    saved, discarded, dismissed = QSignalSpy(choice.save_requested), QSignalSpy(choice.discard_requested), QSignalSpy(choice.dismissed)
    choice.discard_button.click()
    choice.cancel_button.click()
    choice.save_button.click()
    assert (saved.count(), discarded.count(), dismissed.count()) == (1, 1, 1)

def test_the_save_button_locks_after_a_click_and_is_back_on_the_next_ask(choice):
    choice.show_ask("T", "B", "Salvar")
    saved = QSignalSpy(choice.save_requested)
    choice.save_button.click()
    choice.save_button.click()
    assert saved.count() == 1
    assert not choice.save_button.isEnabled()
    choice.show_ask("T", "B", "Salvar")
    assert choice.save_button.isEnabled()

def test_escape_dismisses_the_choice_dialog(choice):
    dismissed = QSignalSpy(choice.dismissed)
    QTest.keyClick(choice, Qt.Key.Key_Escape)
    assert dismissed.count() == 1

def test_the_safe_button_has_the_focus_by_default(choice):
    choice.show_ask("T", "B", "Salvar")
    choice.focus_default()
    assert choice.cancel_button.hasFocus() or not choice.isActiveWindow()

def test_the_choice_dialog_grows_with_a_long_text_and_keeps_the_buttons_inside(choice):
    choice.show_ask("Título", "Texto " * 4, "Salvar")
    choice.fit_to(460)
    short = choice.height()
    choice.show_ask("Título", "Texto muito comprido " * 25, "Salvar")
    choice.fit_to(460)
    assert choice.height() > short
    inner = choice.contentsRect()
    for child in (choice.title, choice.body, choice.cancel_button, choice.save_button):
        assert inner.contains(child.geometry().adjusted(0, 0, -1, -1))

def test_the_menu_for_an_unsaved_map(menu):
    menu.show_state(None, True, 0, True)
    assert menu.name_label.full_text == tr("collections.unsaved_map")
    assert not menu.status_label.isVisibleTo(menu)
    assert not menu.save_button.isVisibleTo(menu)
    assert menu.save_as_button.text() == tr("collections.save_map")
    assert menu.collections_button.text() == "Coleções (0/5)"

def test_the_menu_for_a_saved_and_untouched_map(menu):
    menu.show_state("Pesquisa", False, 2, True)
    assert menu.name_label.full_text == "Pesquisa"
    assert not menu.status_label.isVisibleTo(menu)
    assert not menu.save_button.isVisibleTo(menu)
    assert menu.save_as_button.text() == tr("collections.save_as")
    assert menu.collections_button.text() == f"Coleções (2/{MAX_COLLECTIONS})"

def test_the_menu_for_a_saved_and_modified_map(menu):
    menu.show_state("Pesquisa", True, 2, True)
    assert menu.status_label.isVisibleTo(menu)
    assert menu.status_label.text() == tr("collections.modified")
    assert menu.save_button.isVisibleTo(menu)
    assert menu.save_button.text() == tr("collections.save")

def test_the_menu_is_taller_when_it_also_shows_the_status_and_the_save_button(menu):
    menu.show_state("Pesquisa", False, 1, True)
    plain = menu.height()
    menu.show_state("Pesquisa", True, 1, True)
    assert menu.height() > plain
    menu.show_state("Pesquisa", False, 1, True)
    assert menu.height() == plain

def test_the_menu_keeps_every_widget_inside_its_card(menu):
    for args in ((None, True, 0, True), ("Pesquisa", False, 1, True), ("Pesquisa", True, 1, True)):
        menu.show_state(*args)
        inner = menu.contentsRect()
        for child in (menu.name_label, menu.save_as_button, menu.collections_button):
            assert inner.contains(child.geometry().adjusted(0, 0, -1, -1))
        if args[2:3] and args[0] and args[1]:
            assert inner.contains(menu.save_button.geometry().adjusted(0, 0, -1, -1))

def test_the_menu_has_a_fixed_discreet_width(menu):
    assert menu.width() == WIDTH == 190

def test_without_storage_saving_is_off_but_the_panel_stays_reachable(menu):
    menu.show_state("Pesquisa", True, 0, False)
    assert not menu.save_button.isEnabled()
    assert not menu.save_as_button.isEnabled()
    assert menu.collections_button.isEnabled()
    menu.show_state("Pesquisa", True, 0, True)
    assert menu.save_button.isEnabled() and menu.save_as_button.isEnabled()

def test_the_menu_buttons_emit_their_signals(menu):
    menu.show_state("Pesquisa", True, 1, True)
    saves, save_as, panel = QSignalSpy(menu.save_requested), QSignalSpy(menu.save_as_requested), QSignalSpy(menu.collections_requested)
    menu.save_button.click()
    menu.save_as_button.click()
    menu.collections_button.click()
    assert (saves.count(), save_as.count(), panel.count()) == (1, 1, 1)

def test_the_menu_never_steals_the_keyboard_focus(menu):
    for button in (menu.save_button, menu.save_as_button, menu.collections_button):
        assert button.focusPolicy() == Qt.FocusPolicy.NoFocus

def test_a_long_name_is_shortened_but_its_tooltip_keeps_the_whole_name(menu):
    long_name = "Pesquisa muito comprida sobre arquitetura de navegadores " * 1
    menu.show_state(long_name[:MAX_NAME_LENGTH], False, 1, True)
    assert menu.name_label.toolTip() == long_name[:MAX_NAME_LENGTH]
    assert menu.name_label.text() != menu.name_label.full_text
    assert menu.name_label.width() <= menu.width()

def test_the_panel_lists_newest_first_with_page_counts_and_times(panel):
    assert titles(panel) == ["Compras", "Pesquisa"]
    assert subtitles(panel) == ["1 página", "3 páginas"]
    assert panel.rows[0].meta.startswith("Hoje, ")
    assert panel.rows[0].url == "Compras"
    assert panel.heading_label.text() == "Coleções"

def test_the_page_count_text_is_singular_only_for_one():
    assert pages_label(1) == "1 página"
    assert pages_label(2) == "2 páginas"
    assert pages_label(5) == "5 páginas"

def test_the_panel_has_no_search_box_and_focuses_the_list(panel):
    assert not panel.search.isVisible()
    assert panel.list.hasFocus() or not panel.isActiveWindow()

def test_an_empty_panel_explains_how_to_save_a_map(app, storage):
    widget = CollectionsPanel(storage)
    widget.resize(460, 440)
    widget.open_panel()
    assert widget.rows == []
    assert widget.empty_label.text() == tr("collections.empty")
    assert widget.empty_label.isVisibleTo(widget)
    widget.deleteLater()

def test_a_panel_without_storage_says_so(app):
    widget = CollectionsPanel(NullStorage())
    widget.open_panel()
    assert widget.empty_label.text() == tr("panel.unavailable")
    widget.deleteLater()

def test_choosing_a_row_announces_its_collection(panel, storage):
    spy = QSignalSpy(panel.collection_chosen)
    wanted = next(c for c in storage.collections() if c.name == "Pesquisa")
    QTest.mouseClick(
        panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        panel.list.visualItemRect(panel.list.item(1)).center(),
    )
    assert spy.count() == 1
    assert spy.at(0) == [wanted.id]

def test_ctrl_click_and_middle_click_also_just_choose_the_collection(panel):
    spy = QSignalSpy(panel.collection_chosen)
    center = panel.list.visualItemRect(panel.list.item(0)).center()
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, center)
    QTest.mouseClick(panel.list.viewport(), Qt.MouseButton.MiddleButton, Qt.KeyboardModifier.NoModifier, center)
    assert spy.count() == 2

def test_enter_on_the_list_chooses_the_current_row(panel, storage):
    spy = QSignalSpy(panel.collection_chosen)
    panel.list.setCurrentRow(1)
    panel.list.setFocus()
    QTest.keyClick(panel.list, ENTER)
    assert spy.count() == 1
    assert spy.at(0) == [next(c.id for c in storage.collections() if c.name == "Pesquisa")]

def test_the_pencil_asks_to_rename_that_row(panel, storage):
    spy = QSignalSpy(panel.rename_requested)
    click_edit(panel, 1)
    assert spy.count() == 1
    assert spy.at(0) == [next(c.id for c in storage.collections() if c.name == "Pesquisa")]
    assert QSignalSpy(panel.collection_chosen).count() == 0

def test_f2_asks_to_rename_the_current_row(panel, storage):
    spy = QSignalSpy(panel.rename_requested)
    panel.list.setCurrentRow(0)
    panel.list.setFocus()
    QTest.keyClick(panel.list, Qt.Key.Key_F2)
    assert spy.count() == 1
    assert spy.at(0) == [next(c.id for c in storage.collections() if c.name == "Compras")]

def test_the_first_x_click_only_asks_for_confirmation(panel, storage):
    removed = QSignalSpy(panel.removed)
    click_remove(panel, 0)
    assert len(storage.collections()) == 2
    assert removed.count() == 0
    assert subtitles(panel)[0] == tr("collections.confirm_delete")
    assert subtitles(panel)[1] == "3 páginas"
    assert panel.confirming_key == panel.rows[0].key

def test_the_second_x_click_on_the_same_row_deletes_it(panel, storage):
    removed = QSignalSpy(panel.removed)
    click_remove(panel, 0)
    click_remove(panel, 0)
    assert [c.name for c in storage.collections()] == ["Pesquisa"]
    assert titles(panel) == ["Pesquisa"]
    assert removed.count() == 1
    assert panel.confirming_key is None
    assert not panel.confirm_timer.isActive()

def test_confirming_one_row_and_clicking_another_moves_the_confirmation(panel, storage):
    click_remove(panel, 0)
    click_remove(panel, 1)
    assert len(storage.collections()) == 2
    assert subtitles(panel) == ["1 página", tr("collections.confirm_delete")]
    assert panel.confirming_key == panel.rows[1].key

def test_the_delete_key_follows_the_same_two_steps(panel, storage):
    panel.list.setCurrentRow(1)
    panel.list.setFocus()
    QTest.keyClick(panel.list, Qt.Key.Key_Delete)
    assert len(storage.collections()) == 2
    QTest.keyClick(panel.list, Qt.Key.Key_Delete)
    assert [c.name for c in storage.collections()] == ["Compras"]

def test_the_confirmation_expires_by_itself(panel):
    assert panel.confirm_timer.interval() == CONFIRM_TIMEOUT_MS == 4000
    click_remove(panel, 0)
    assert panel.confirm_timer.isActive()
    panel.confirm_timer.timeout.emit()
    assert panel.confirming_key is None
    assert subtitles(panel) == ["1 página", "3 páginas"]

def test_closing_and_reopening_the_panel_forgets_a_pending_confirmation(panel, storage):
    click_remove(panel, 0)
    panel.close_panel()
    assert panel.confirming_key is None
    panel.open_panel()
    assert subtitles(panel) == ["1 página", "3 páginas"]
    assert len(storage.collections()) == 2

def test_deleting_the_last_collection_shows_the_empty_message(panel):
    for _ in range(2):
        click_remove(panel, 0)
        click_remove(panel, 0)
    assert panel.rows == []
    assert panel.empty_label.text() == tr("collections.empty")

def test_escape_closes_the_panel(panel):
    closed = QSignalSpy(panel.close_requested)
    QTest.keyClick(panel.list, Qt.Key.Key_Escape)
    assert closed.count() == 1

def test_the_up_key_on_the_first_row_does_not_try_to_focus_the_hidden_search(panel):
    panel.list.setCurrentRow(0)
    panel.list.setFocus()
    QTest.keyClick(panel.list, Qt.Key.Key_Up)
    assert not panel.search.hasFocus()

def test_other_panels_do_not_get_a_pencil():
    from guild.ui.list_panel import _RowDelegate

    assert _RowDelegate().edit_enabled is False
