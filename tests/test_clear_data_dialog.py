import time
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEnginePermission
from shiboken6 import delete as delete_qobject
from guild.core.data_cleaner import (
    ALL_KINDS,
    ALL_TIME,
    CACHE,
    COOKIES,
    DAY,
    HISTORY,
    HOUR,
    MONTH,
    PERIODS,
    PERMISSIONS,
    SEARCHES,
    WEEK,
    WHOLE_PERIOD_KINDS,
)
from guild.core.session import SessionPage, SessionSnapshot
from guild.core.storage import Storage
from guild.ui import theme
from guild.ui.browser_profile import create_private_profile
from guild.ui.clear_data_dialog import (
    CONFIRM,
    DONE,
    FAILED,
    MAX_WIDTH,
    MIN_BODY_HEIGHT,
    MIN_WIDTH,
    ClearDataDialog,
)
from guild.ui.main_window import MainWindow
from guild.i18n import tr
from tests.helpers import make_page, run_js, show_and_settle, wait_until
from tests.test_permissions import FakePermission

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier

@pytest.fixture
def dialog(app):
    widget = ClearDataDialog()
    yield widget
    widget.deleteLater()

def record(signal):
    calls = []
    signal.connect(lambda *args: calls.append(args))
    return calls

def test_the_dialog_starts_hidden_in_the_confirmation_state(dialog):
    assert not dialog.isVisible()
    assert dialog.state == CONFIRM
    assert dialog.title.text() == tr("clear.title")
    assert dialog.cancel_button.text() == "Cancelar"
    assert dialog.confirm_button.text() == "Limpar dados"

def test_the_confirmation_names_what_is_kept_and_what_stays_unerased(dialog):
    text = dialog.body.text()
    for word in ("Favoritos", "coleções", "mapa", "sessão"):
        assert word in text
    assert "armazenamento local" in dialog.note.text()
    assert "cookies" in dialog.signout_note.text()
    assert "todo o período" in dialog.period_note.text()

def test_the_choices_are_named_as_agreed_and_in_order(dialog):
    assert list(dialog.period_buttons) == list(PERIODS)
    assert list(dialog.kind_buttons) == list(ALL_KINDS)
    assert [b.toolTip() for b in dialog.period_buttons.values()] == [
        "Última hora",
        "Últimas 24 horas",
        "Últimos 7 dias",
        "Últimas 4 semanas",
        "Todo o período",
    ]
    assert [b.toolTip() for b in dialog.kind_buttons.values()] == [
        "Histórico de visitas",
        "Pesquisas recentes",
        "Cookies",
        "Cache",
        "Permissões dos sites",
    ]

def test_it_opens_with_the_whole_period_and_everything_marked(dialog):
    dialog.show()
    assert dialog.period == ALL_TIME
    assert dialog.kinds == ALL_KINDS
    assert all(button.isEnabled() for button in dialog.kind_buttons.values())
    assert dialog.confirm_button.isEnabled()
    assert dialog.signout_note.isVisible()
    assert not dialog.period_note.isVisible()

@pytest.mark.parametrize("period", PERIODS)
def test_choosing_a_period_checks_only_that_one(dialog, period):
    dialog.show()
    dialog.period_buttons[period].click()
    assert dialog.period == period
    assert [key for key, button in dialog.period_buttons.items() if button.isChecked()] == [period]

def test_clicking_the_chosen_period_again_keeps_it(dialog):
    dialog.show()
    dialog.period_buttons[DAY].click()
    dialog.period_buttons[DAY].click()
    assert dialog.period == DAY

@pytest.mark.parametrize("period", [HOUR, DAY, WEEK, MONTH])
def test_a_limited_period_locks_the_kinds_that_have_no_range(dialog, period):
    dialog.show()
    dialog.period_buttons[period].click()
    for kind in WHOLE_PERIOD_KINDS:
        button = dialog.kind_buttons[kind]
        assert not button.isEnabled()
        assert not button.isChecked()
    for kind in (HISTORY, SEARCHES):
        button = dialog.kind_buttons[kind]
        assert button.isEnabled()
        assert button.isChecked()
    assert dialog.kinds == (HISTORY, SEARCHES)
    assert dialog.period_note.isVisible()
    assert not dialog.signout_note.isVisible()
    assert dialog.confirm_button.isEnabled()

def test_returning_to_the_whole_period_gives_back_what_was_marked(dialog):
    dialog.show()
    dialog.kind_buttons[CACHE].click()
    dialog.period_buttons[HOUR].click()
    dialog.period_buttons[ALL_TIME].click()
    assert dialog.kinds == (HISTORY, SEARCHES, COOKIES, PERMISSIONS)
    assert all(button.isEnabled() for button in dialog.kind_buttons.values())
    assert not dialog.kind_buttons[CACHE].isChecked()
    assert not dialog.period_note.isVisible()

def test_unchecking_a_kind_removes_it_and_checking_it_again_restores_it(dialog):
    dialog.show()
    dialog.kind_buttons[SEARCHES].click()
    assert dialog.kinds == (HISTORY, COOKIES, CACHE, PERMISSIONS)
    dialog.kind_buttons[SEARCHES].click()
    assert dialog.kinds == ALL_KINDS

def test_a_choice_made_in_a_limited_period_is_kept_when_going_back(dialog):
    dialog.show()
    dialog.period_buttons[WEEK].click()
    dialog.kind_buttons[HISTORY].click()
    dialog.period_buttons[ALL_TIME].click()
    assert dialog.kinds == (SEARCHES, COOKIES, CACHE, PERMISSIONS)

def test_the_confirm_button_needs_at_least_one_kind(dialog):
    dialog.show()
    for kind in ALL_KINDS[:-1]:
        dialog.kind_buttons[kind].click()
        assert dialog.confirm_button.isEnabled()
    dialog.kind_buttons[ALL_KINDS[-1]].click()
    assert dialog.kinds == ()
    assert not dialog.confirm_button.isEnabled()
    dialog.kind_buttons[CACHE].click()
    assert dialog.confirm_button.isEnabled()

def test_nothing_left_in_a_limited_period_blocks_until_the_whole_period_is_chosen(dialog):
    dialog.show()
    dialog.period_buttons[HOUR].click()
    dialog.kind_buttons[HISTORY].click()
    dialog.kind_buttons[SEARCHES].click()
    assert dialog.kinds == ()
    assert not dialog.confirm_button.isEnabled()
    dialog.period_buttons[ALL_TIME].click()
    assert dialog.kinds == (COOKIES, CACHE, PERMISSIONS)
    assert dialog.confirm_button.isEnabled()

def test_a_blocked_confirm_button_does_not_report(dialog):
    dialog.show()
    for kind in ALL_KINDS:
        dialog.kind_buttons[kind].click()
    confirmed = record(dialog.confirmed)
    QTest.mouseClick(dialog.confirm_button, Qt.MouseButton.LeftButton)
    assert confirmed == []

def test_a_locked_kind_ignores_clicks_and_keeps_its_mark(dialog):
    dialog.show()
    dialog.period_buttons[DAY].click()
    QTest.mouseClick(dialog.kind_buttons[COOKIES], Qt.MouseButton.LeftButton)
    assert not dialog.kind_buttons[COOKIES].isChecked()
    dialog.period_buttons[ALL_TIME].click()
    assert dialog.kind_buttons[COOKIES].isChecked()

def test_the_sign_out_warning_follows_the_cookies_choice(dialog):
    dialog.show()
    assert dialog.signout_note.isVisible()
    dialog.kind_buttons[COOKIES].click()
    assert not dialog.signout_note.isVisible()
    dialog.kind_buttons[COOKIES].click()
    assert dialog.signout_note.isVisible()

def test_the_space_key_toggles_the_focused_kind(dialog):
    dialog.show()
    button = dialog.kind_buttons[CACHE]
    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)
    assert CACHE not in dialog.kinds
    QTest.keyClick(button, Qt.Key.Key_Space)
    assert CACHE in dialog.kinds

def test_changing_the_choices_after_confirming_does_not_enable_the_button_again(dialog):
    dialog.show()
    dialog.confirm_button.click()
    dialog.kind_buttons[CACHE].click()
    dialog.period_buttons[HOUR].click()
    assert not dialog.confirm_button.isEnabled()

def test_showing_the_confirmation_again_restores_the_defaults(dialog):
    dialog.show()
    dialog.period_buttons[WEEK].click()
    dialog.kind_buttons[HISTORY].click()
    dialog.show_result([])
    dialog.show_confirmation()
    assert dialog.period == ALL_TIME
    assert dialog.kinds == ALL_KINDS
    assert all(button.isEnabled() for button in dialog.kind_buttons.values())
    assert dialog.scroll.isVisible()

def test_the_choices_are_hidden_in_the_result(dialog):
    dialog.show()
    dialog.show_result([])
    assert not dialog.scroll.isVisible()
    assert not dialog.period_note.isVisible()
    assert not dialog.signout_note.isVisible()
    dialog.show_confirmation()
    dialog.show_result(["cache"])
    assert not dialog.scroll.isVisible()

def test_the_selection_is_still_readable_after_the_result(dialog):
    dialog.show()
    dialog.period_buttons[DAY].click()
    dialog.kind_buttons[SEARCHES].click()
    dialog.show_result([])
    assert dialog.period == DAY
    assert dialog.kinds == (HISTORY,)

@pytest.mark.parametrize(
    ("period", "unchecked", "items", "label"),
    [
        (ALL_TIME, [], "histórico, pesquisas recentes, cookies, cache, permissões", "Todo o período"),
        (HOUR, [], "histórico, pesquisas recentes", "Última hora"),
        (DAY, [SEARCHES], "histórico", "Últimas 24 horas"),
        (WEEK, [HISTORY], "pesquisas recentes", "Últimos 7 dias"),
        (MONTH, [], "histórico, pesquisas recentes", "Últimas 4 semanas"),
        (ALL_TIME, [HISTORY, SEARCHES, COOKIES], "cache, permissões", "Todo o período"),
    ],
)
def test_the_result_names_what_was_cleaned_and_the_period(dialog, period, unchecked, items, label):
    dialog.show()
    dialog.period_buttons[period].click()
    for kind in unchecked:
        dialog.kind_buttons[kind].click()
    dialog.show_result([])
    assert dialog.state == DONE
    assert dialog.body.text() == f"Apagados: {items}.\nPeríodo: {label}."

def test_a_partial_result_still_lists_only_what_failed_in_a_limited_period(dialog):
    dialog.show()
    dialog.period_buttons[HOUR].click()
    dialog.show_result(["searches"])
    assert dialog.state == FAILED
    assert dialog.body.text() == tr("clear.failed_body", items="pesquisas recentes")

@pytest.fixture
def styled(app):
    previous = app.styleSheet()
    app.setStyleSheet(theme.stylesheet())
    yield
    app.setStyleSheet(previous)

@pytest.mark.parametrize("width", [MIN_WIDTH, 420, MAX_WIDTH])
def test_every_choice_fits_its_column_or_is_elided_with_the_full_name_in_the_tip(dialog, styled, width):
    dialog.fit_to(width)
    dialog.show()
    QTest.qWait(50)
    for button in (*dialog.period_buttons.values(), *dialog.kind_buttons.values()):
        full = button.toolTip()
        assert button.fontMetrics().horizontalAdvance(button.text()) <= button.width() - 12
        if button.text() != full:
            assert button.text().endswith("…")
            assert full.startswith(button.text()[:-1])

def test_nothing_is_elided_at_the_widest_width(dialog, styled):
    dialog.fit_to(MAX_WIDTH)
    dialog.show()
    QTest.qWait(50)
    for button in (*dialog.period_buttons.values(), *dialog.kind_buttons.values()):
        assert button.text() == button.toolTip()

def test_the_two_columns_have_the_same_width_and_the_buttons_the_same_height(dialog, styled):
    dialog.fit_to(MAX_WIDTH)
    dialog.show()
    QTest.qWait(50)
    widths = {button.width() for button in (*dialog.period_buttons.values(), *dialog.kind_buttons.values())}
    assert max(widths) - min(widths) <= 1
    assert {button.height() for button in dialog.period_buttons.values()} == {32}
    assert {button.height() for button in dialog.kind_buttons.values()} == {32}
    for period, kind in zip(dialog.period_buttons.values(), dialog.kind_buttons.values()):
        assert period.geometry().top() == kind.geometry().top()

@pytest.mark.parametrize("width", [MIN_WIDTH, 420, MAX_WIDTH])
@pytest.mark.parametrize("state", ["all", "hour", "none_cookies"])
def test_the_height_fits_the_content_with_the_choices_showing(dialog, styled, width, state):
    if state == "hour":
        dialog.period_buttons[HOUR].click()
    if state == "none_cookies":
        dialog.kind_buttons[COOKIES].click()
    dialog.fit_to(width)
    dialog.show()
    QTest.qWait(50)
    for label in (dialog.title, dialog.body, dialog.note, dialog.period_note, dialog.signout_note):
        if not label.isVisibleTo(dialog):
            continue
        needed = label.heightForWidth(label.width()) if label.hasHeightForWidth() else label.sizeHint().height()
        assert 0 <= label.height() - needed <= 1
    assert dialog.scroll.height() >= dialog.options.layout().sizeHint().height()
    assert dialog.scroll.verticalScrollBar().maximum() == 0
    gap = dialog.layout().spacing()
    for upper, lower in ((dialog.title, dialog.body), (dialog.body, dialog.scroll), (dialog.scroll, dialog.note)):
        assert lower.geometry().top() - upper.geometry().bottom() - 1 == gap
    assert dialog.note.geometry().bottom() < dialog.cancel_button.geometry().top()
    card_bottom = dialog.height() - dialog._pad - dialog._shadow_dy
    assert 14 <= card_bottom - dialog.cancel_button.geometry().bottom() <= 16

def test_a_narrow_column_elides_the_names_and_keeps_the_full_name_in_the_tip(dialog, styled):
    dialog._elide(200)
    limit = (200 - 12) // 2 - 28
    elided = 0
    for button in (*dialog.period_buttons.values(), *dialog.kind_buttons.values()):
        assert button.fontMetrics().horizontalAdvance(button.text()) <= limit
        if button.text() != button.toolTip():
            elided += 1
            assert button.text().endswith("…")
    assert elided >= 4
    dialog._elide(440)
    for button in (*dialog.period_buttons.values(), *dialog.kind_buttons.values()):
        assert button.text() == button.toolTip()

def test_the_elision_is_redone_every_time_the_card_is_fitted(dialog, styled):
    dialog._elide(200)
    dialog.fit_to(MAX_WIDTH)
    for button in (*dialog.period_buttons.values(), *dialog.kind_buttons.values()):
        assert button.text() == button.toolTip()

def test_with_no_period_checked_the_narrowest_one_is_used(dialog):
    dialog._period_group.setExclusive(False)
    for button in dialog.period_buttons.values():
        button.setChecked(False)
    assert dialog.period == HOUR

def test_the_height_follows_the_notes_that_are_showing(dialog, styled):
    dialog.fit_to(MAX_WIDTH)
    whole = dialog.height()
    dialog.kind_buttons[COOKIES].click()
    dialog.fit_to(MAX_WIDTH)
    assert dialog.height() < whole
    dialog.kind_buttons[COOKIES].click()
    dialog.fit_to(MAX_WIDTH)
    assert dialog.height() == whole
    dialog.period_buttons[HOUR].click()
    dialog.fit_to(MAX_WIDTH)
    assert dialog.period_note.isVisibleTo(dialog)
    assert not dialog.signout_note.isVisibleTo(dialog)
    assert dialog.height() >= whole - 2

def test_a_short_window_makes_the_choices_scroll_and_the_card_fits(dialog, styled):
    dialog.fit_to(MAX_WIDTH, 10_000)
    full = dialog.height()
    available = 330
    dialog.fit_to(MAX_WIDTH, available)
    dialog.show()
    QTest.qWait(50)
    assert dialog.height() <= available
    assert dialog.height() < full
    assert dialog.scroll.verticalScrollBar().maximum() > 0
    assert dialog.scroll.height() >= MIN_BODY_HEIGHT
    assert dialog.confirm_button.isVisible()
    assert dialog.rect().contains(dialog.confirm_button.mapTo(dialog, dialog.confirm_button.rect().bottomRight()))

def test_an_extremely_short_window_still_keeps_a_usable_minimum(dialog, styled):
    dialog.fit_to(MAX_WIDTH, 10)
    assert dialog.scroll.height() == MIN_BODY_HEIGHT

def test_enough_height_leaves_no_scroll(dialog, styled):
    dialog.fit_to(MAX_WIDTH, 10_000)
    dialog.show()
    QTest.qWait(50)
    assert dialog.scroll.verticalScrollBar().maximum() == 0

def test_cancel_only_dismisses(dialog):
    dialog.show()
    dismissed, confirmed = record(dialog.dismissed), record(dialog.confirmed)
    QTest.mouseClick(dialog.cancel_button, Qt.MouseButton.LeftButton)
    assert len(dismissed) == 1
    assert confirmed == []

def test_confirm_reports_once_and_blocks_a_second_click(dialog):
    dialog.show()
    confirmed = record(dialog.confirmed)
    QTest.mouseClick(dialog.confirm_button, Qt.MouseButton.LeftButton)
    assert len(confirmed) == 1
    assert not dialog.confirm_button.isEnabled()
    QTest.mouseClick(dialog.confirm_button, Qt.MouseButton.LeftButton)
    assert len(confirmed) == 1

def test_escape_dismisses(dialog):
    dialog.show()
    dismissed = record(dialog.dismissed)
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert len(dismissed) == 1

def test_a_successful_result_offers_only_to_close(dialog):
    dialog.show()
    dialog.show_result([])
    assert dialog.state == DONE
    assert dialog.title.text() == tr("clear.done_title")
    assert not dialog.confirm_button.isVisible()
    assert not dialog.note.isVisible()
    assert dialog.cancel_button.text() == "Fechar"

def test_a_partial_result_lists_what_failed(dialog):
    dialog.show()
    dialog.show_result(["cookies", "cache"])
    assert dialog.state == FAILED
    assert dialog.title.text() == tr("clear.failed_title")
    assert "cookies, cache" in dialog.body.text()
    assert dialog.cancel_button.text() == "Fechar"

def test_showing_the_confirmation_again_resets_everything(dialog):
    dialog.show()
    dialog.show_result(["cache"])
    dialog.show_confirmation()
    assert dialog.state == CONFIRM
    assert dialog.title.text() == tr("clear.title")
    assert dialog.confirm_button.isVisible()
    assert dialog.confirm_button.isEnabled()
    assert dialog.note.isVisible()
    assert dialog.cancel_button.text() == "Cancelar"

def test_the_width_follows_the_space_available(dialog):
    dialog.fit_to(10_000)
    assert dialog.width() == MAX_WIDTH
    dialog.fit_to(420)
    assert dialog.width() == 420
    dialog.fit_to(10)
    assert dialog.width() == MIN_WIDTH

def test_a_narrower_dialog_is_taller_and_a_result_is_shorter(dialog):
    dialog.show()
    dialog.fit_to(MAX_WIDTH)
    wide = dialog.height()
    dialog.fit_to(MIN_WIDTH)
    assert dialog.height() > wide
    dialog.fit_to(MAX_WIDTH)
    dialog.show_result([])
    dialog.fit_to(MAX_WIDTH)
    assert dialog.height() < wide

@pytest.mark.parametrize("width", [MIN_WIDTH, 420, MAX_WIDTH])
def test_nothing_is_clipped_at_any_width(dialog, width):
    dialog.fit_to(width)
    dialog.show()
    QTest.qWait(50)
    assert dialog.body.height() >= dialog.body.heightForWidth(dialog.body.width())
    assert dialog.note.height() >= dialog.note.heightForWidth(dialog.note.width())
    assert dialog.body.geometry().bottom() < dialog.note.geometry().top()
    assert dialog.note.geometry().bottom() < dialog.cancel_button.geometry().top()
    assert dialog.rect().contains(dialog.confirm_button.mapTo(dialog, dialog.confirm_button.rect().bottomRight()))

@pytest.mark.parametrize("width", [MIN_WIDTH, 420, MAX_WIDTH])
@pytest.mark.parametrize("failed", [None, [], ["cache"], ["history", "cookies"]])
def test_the_height_fits_the_content_exactly(dialog, width, failed):
    if failed is not None:
        dialog.show_result(failed)
    dialog.fit_to(width)
    dialog.show()
    QTest.qWait(50)
    for label in (dialog.title, dialog.body, dialog.note):
        if not label.isVisibleTo(dialog):
            continue
        needed = label.heightForWidth(label.width()) if label.hasHeightForWidth() else label.sizeHint().height()
        assert 0 <= label.height() - needed <= 1
    card_bottom = dialog.height() - dialog._pad - dialog._shadow_dy
    assert 14 <= card_bottom - dialog.cancel_button.geometry().bottom() <= 16

def test_confirming_and_reopening_the_widget_enables_the_button_again(dialog):
    dialog.show()
    dialog.confirm_button.click()
    assert not dialog.confirm_button.isEnabled()
    dialog.show_result([])
    dialog.show_confirmation()
    assert dialog.confirm_button.isEnabled()

def test_the_default_focus_is_on_cancel(dialog):
    dialog.show()
    dialog.focus_default()
    assert dialog.cancel_button.hasFocus() or not dialog.isActiveWindow()

@pytest.fixture
def storage():
    db = Storage()
    db.add_visit("https://example.com/", "Exemplo")
    db.add_visit("https://example.org/", "Outro")
    db.add_bookmark("https://example.com/", "Exemplo")
    db.save_session(SessionSnapshot((SessionPage(1, None, "https://example.com/", "Exemplo", 1.0, 2.0, 1),), 1))
    yield db
    db.close()

@pytest.fixture
def site(tmp_path):
    return make_page(tmp_path, "a.html", "A")

@pytest.fixture
def make_window(app, storage):
    made = []

    def make(url, private=False, profile=None, with_storage=True):
        profile = profile or create_private_profile()
        window = MainWindow(start_url=url, profile=profile, storage=storage if with_storage else None, private=private)
        made.append((window, profile))
        show_and_settle(window)
        wait_until(lambda: window.page.title() == "A")
        return window

    yield make
    for window, profile in made:
        window.close()
        delete_qobject(window)
        QTest.qWait(150)
        delete_qobject(profile)
    QTest.qWait(100)

def test_ctrl_shift_delete_opens_the_confirmation(make_window, site):
    window = make_window(site)
    assert not window.clear_dialog.isVisible()
    QTest.keyClick(window.view, Qt.Key.Key_Delete, CTRL | SHIFT)
    assert wait_until(lambda: window.clear_dialog.isVisible())
    assert window.clear_dialog.state == CONFIRM
    assert window.panel_scrim.isVisible()

def test_plain_delete_and_ctrl_delete_do_not_open_it(make_window, site):
    window = make_window(site)
    QTest.keyClick(window.view, Qt.Key.Key_Delete)
    QTest.keyClick(window.view, Qt.Key.Key_Delete, CTRL)
    QTest.qWait(300)
    assert not window.clear_dialog.isVisible()

def test_the_menu_has_the_entry_with_its_shortcut(make_window, site):
    window = make_window(site)
    actions = {action.text(): action for action in window.menu_button.menu().actions()}
    entry = actions["Limpar dados de navegação\tCtrl+Shift+Delete"]
    assert entry.isEnabled()
    entry.trigger()
    assert wait_until(lambda: window.clear_dialog.isVisible())

def test_private_windows_cannot_clear_anything(make_window, site):
    window = make_window(site, private=True)
    actions = {action.text(): action for action in window.menu_button.menu().actions()}
    assert not actions["Limpar dados de navegação\tCtrl+Shift+Delete"].isEnabled()
    QTest.keyClick(window.view, Qt.Key.Key_Delete, CTRL | SHIFT)
    window.open_clear_data_dialog()
    QTest.qWait(300)
    assert not window.clear_dialog.isVisible()
    assert not window.panel_scrim.isVisible()

def test_opening_it_twice_keeps_the_current_state(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    window.clear_dialog.confirm_button.click()
    assert window.clear_dialog.state == DONE
    window.open_clear_data_dialog()
    assert window.clear_dialog.state == DONE

def test_cancel_closes_without_clearing(make_window, site, storage):
    window = make_window(site)
    before = len(storage.visits())
    window.open_clear_data_dialog()
    window.clear_dialog.cancel_button.click()
    assert not window.clear_dialog.isVisible()
    assert not window.panel_scrim.isVisible()
    assert len(storage.visits()) == before

def test_escape_in_the_dialog_closes_without_clearing(make_window, site, storage):
    window = make_window(site)
    before = len(storage.visits())
    window.open_clear_data_dialog()
    QTest.keyClick(window.clear_dialog, Qt.Key.Key_Escape)
    assert not window.clear_dialog.isVisible()
    assert len(storage.visits()) == before

def test_clicking_outside_closes_without_clearing(make_window, site, storage):
    window = make_window(site)
    before = len(storage.visits())
    window.open_clear_data_dialog()
    QTest.mouseClick(window.panel_scrim, Qt.MouseButton.LeftButton, pos=QPoint(5, window.panel_scrim.height() - 5))
    assert not window.clear_dialog.isVisible()
    assert not window.panel_scrim.isVisible()
    assert len(storage.visits()) == before

def test_confirming_clears_the_history_and_keeps_favorites_and_session(make_window, site, storage):
    storage.add_typed("google.com")
    window = make_window(site)
    window.open_clear_data_dialog()
    window.clear_dialog.confirm_button.click()
    assert storage.visits() == []
    assert storage.typed() == []
    assert [b.url for b in storage.bookmarks()] == ["https://example.com/"]
    assert storage.load_session() is not None
    assert window.clear_dialog.state == DONE
    assert window.clear_dialog.isVisible()
    window.clear_dialog.cancel_button.click()
    assert not window.clear_dialog.isVisible()
    assert not window.panel_scrim.isVisible()

def test_confirming_forgets_the_saved_permissions_of_the_windows_profile(make_window, site):
    profile = create_private_profile()
    window = make_window(site, profile=profile)
    kind = QWebEnginePermission.PermissionType.Notifications
    profile.queryPermission(window.page.url(), kind).grant()
    assert len(profile.listAllPermissions()) == 1
    window.open_clear_data_dialog()
    window.clear_dialog.confirm_button.click()
    assert profile.listAllPermissions() == []

def test_a_failure_is_shown_and_the_rest_is_still_cleaned(make_window, site, storage, monkeypatch):
    profile = create_private_profile()
    window = make_window(site, profile=profile)
    kind = QWebEnginePermission.PermissionType.Notifications
    profile.queryPermission(window.page.url(), kind).grant()

    def broken():
        raise RuntimeError("falha")

    monkeypatch.setattr(storage, "clear_visits", broken)
    window.open_clear_data_dialog()
    window.clear_dialog.confirm_button.click()
    assert window.clear_dialog.state == FAILED
    assert "histórico" in window.clear_dialog.body.text()
    assert profile.listAllPermissions() == []

def test_a_recent_searches_failure_is_named_and_the_rest_is_still_cleaned(make_window, site, storage, monkeypatch):
    window = make_window(site)

    def broken():
        raise RuntimeError("falha")

    monkeypatch.setattr(storage, "clear_typed", broken)
    window.open_clear_data_dialog()
    window.clear_dialog.confirm_button.click()
    assert window.clear_dialog.state == FAILED
    assert "pesquisas recentes" in window.clear_dialog.body.text()
    assert storage.visits() == []

def test_the_dialog_is_centered_under_the_bar_and_inside_the_window(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    dialog = window.clear_dialog
    area = window.content.geometry()
    assert abs(dialog.geometry().center().x() - area.center().x()) <= 1
    assert abs(dialog.geometry().top() + dialog._pad - (area.top() + 24)) <= 1
    assert window._body.rect().contains(dialog.geometry())
    assert dialog.parent() is window._body

def test_the_dialog_stays_inside_a_small_window(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    window.resize(420, 520)
    QTest.qWait(300)
    assert window._body.rect().contains(window.clear_dialog.geometry())
    assert window.panel_scrim.geometry() == window._body.rect()
    window.resize(1200, 800)
    QTest.qWait(300)
    assert window._body.rect().contains(window.clear_dialog.geometry())
    assert window.panel_scrim.geometry() == window._body.rect()

def test_the_dialog_covers_the_page_and_the_scrim_covers_the_window(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    children = window._body.children()
    assert children.index(window.clear_dialog) > children.index(window.panel_scrim) > children.index(window.content)
    assert window.panel_scrim.geometry() == window._body.rect()

def test_opening_it_closes_a_panel_and_the_find_bar(make_window, site):
    window = make_window(site)
    window.open_find_bar()
    window.open_history()
    assert window.history_panel.isVisible()
    window.open_clear_data_dialog()
    assert not window.history_panel.isVisible()
    assert not window.find_bar.isVisible()
    assert window.clear_dialog.isVisible()
    assert window.panel_scrim.isVisible()

def test_opening_a_panel_closes_the_dialog_and_keeps_the_scrim(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    window.open_history()
    assert not window.clear_dialog.isVisible()
    assert window.history_panel.isVisible()
    assert window.panel_scrim.isVisible()
    window.dismiss_panels()
    assert not window.panel_scrim.isVisible()

def test_closing_a_panel_does_not_remove_the_scrim_under_the_dialog(make_window, site):
    window = make_window(site)
    window.open_history()
    window.open_clear_data_dialog()
    assert window.clear_dialog.isVisible()
    window._on_panel_closed()
    assert window.panel_scrim.isVisible()

def page_has_focus(window):
    proxy = window.view.focusProxy()
    return window.view.hasFocus() or (proxy is not None and proxy.hasFocus())

def test_the_page_gets_the_focus_back_when_the_dialog_closes(make_window, site):
    window = make_window(site)
    window.address.setFocus()
    assert wait_until(lambda: window.address.hasFocus())
    window.open_clear_data_dialog()
    window.address.setFocus()
    assert wait_until(lambda: window.address.hasFocus())
    window.clear_dialog.cancel_button.click()
    assert wait_until(lambda: page_has_focus(window))

def test_closing_when_it_is_not_open_leaves_the_focus_alone(make_window, site):
    window = make_window(site)
    window.address.setFocus()
    assert wait_until(lambda: window.address.hasFocus())
    window.close_clear_dialog()
    assert window.address.hasFocus()

def test_it_works_in_the_map_and_stays_there(make_window, site):
    window = make_window(site)
    window.open_map()
    window.open_clear_data_dialog()
    assert window.clear_dialog.isVisible()
    window.clear_dialog.cancel_button.click()
    assert not window.clear_dialog.isVisible()
    assert window.in_map_mode
    assert not page_has_focus(window)

def test_the_permission_popover_waits_while_the_dialog_is_open(make_window, site):
    window = make_window(site)
    window.manager.permissions.add(window.manager.current_id, FakePermission())
    assert window.permission_popover.isVisible()
    window.open_clear_data_dialog()
    assert not window.permission_popover.isVisible()
    window.clear_dialog.cancel_button.click()
    assert window.permission_popover.isVisible()

def test_the_dialog_in_one_window_does_not_open_in_another(make_window, site):
    first = make_window(site)
    second = make_window(site)
    first.open_clear_data_dialog()
    assert first.clear_dialog.isVisible()
    assert not second.clear_dialog.isVisible()
    assert run_js(second.page, "document.title") == "A"

def test_the_safe_choice_has_the_focus_when_it_opens_and_after_the_result(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    assert wait_until(lambda: window.clear_dialog.cancel_button.hasFocus())
    window.address.setFocus()
    assert wait_until(lambda: window.address.hasFocus())
    window.clear_dialog.confirm_button.click()
    assert wait_until(lambda: window.clear_dialog.cancel_button.hasFocus())

def test_the_result_resizes_the_dialog_and_keeps_it_above_the_scrim(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    confirmation_height = window.clear_dialog.height()
    window.clear_dialog.confirm_button.click()
    dialog = window.clear_dialog
    assert dialog.state == DONE
    assert dialog.height() < confirmation_height
    height = dialog.height()
    dialog.fit_to(dialog.width())
    assert dialog.height() == height
    children = window._body.children()
    assert children.index(dialog) > children.index(window.panel_scrim)
    assert window._body.rect().contains(dialog.geometry())

def test_resizing_the_window_keeps_the_dialog_above_the_scrim(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    window.resize(700, 600)
    QTest.qWait(300)
    children = window._body.children()
    assert children.index(window.clear_dialog) > children.index(window.panel_scrim)

def test_reopening_after_a_confirmation_makes_the_button_usable_again(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    window.clear_dialog.confirm_button.click()
    window.close_clear_dialog()
    window.open_clear_data_dialog()
    assert window.clear_dialog.state == CONFIRM
    assert window.clear_dialog.confirm_button.isEnabled()

def test_each_opening_starts_from_the_whole_period_and_everything_marked(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    dialog = window.clear_dialog
    dialog.period_buttons[HOUR].click()
    dialog.kind_buttons[HISTORY].click()
    dialog.cancel_button.click()
    window.open_clear_data_dialog()
    assert dialog.period == ALL_TIME
    assert dialog.kinds == ALL_KINDS

def test_confirming_a_limited_period_clears_only_the_recent_history_and_searches(make_window, site, storage):
    now = int(time.time())
    storage.clear_visits()
    storage.add_visit("https://velho.example/", "Velho", when=now - 3 * 86_400)
    storage.add_visit("https://recente.example/", "Recente", when=now - 600)
    storage.add_typed("antiga", when=now - 3 * 86_400)
    storage.add_typed("recente", when=now - 600)
    window = make_window(site)
    window.open_clear_data_dialog()
    dialog = window.clear_dialog
    dialog.period_buttons[DAY].click()
    dialog.confirm_button.click()
    assert [v.url for v in storage.visits()] == ["https://velho.example/"]
    assert storage.typed() == ["antiga"]
    assert [b.url for b in storage.bookmarks()] == ["https://example.com/"]
    assert storage.load_session() is not None
    assert dialog.state == DONE
    assert "Últimas 24 horas" in dialog.body.text()
    assert "histórico, pesquisas recentes" in dialog.body.text()

@pytest.mark.parametrize(
    ("period", "kept"),
    [(HOUR, {"semana", "mes", "antigo"}), (DAY, {"semana", "mes", "antigo"}), (WEEK, {"mes", "antigo"}), (MONTH, {"antigo"})],
)
def test_each_period_keeps_what_is_older_than_it(make_window, site, storage, period, kept):
    now = int(time.time())
    storage.clear_visits()
    for name, age in (("agora", 120), ("semana", 3 * 86_400), ("mes", 20 * 86_400), ("antigo", 60 * 86_400)):
        storage.add_visit(f"https://{name}.example/", name, when=now - age)
    if period == HOUR:
        storage.add_visit("https://dia.example/", "dia", when=now - 7200)
        kept = kept | {"dia"}
    window = make_window(site)
    window.open_clear_data_dialog()
    window.clear_dialog.period_buttons[period].click()
    window.clear_dialog.confirm_button.click()
    expected = kept | ({"dia"} if period == DAY else set())
    if period == DAY:
        expected = {"semana", "mes", "antigo"}
    assert {v.title for v in storage.visits()} == expected

def test_a_limited_period_keeps_the_saved_permissions(make_window, site):
    profile = create_private_profile()
    window = make_window(site, profile=profile)
    kind = QWebEnginePermission.PermissionType.Notifications
    profile.queryPermission(window.page.url(), kind).grant()
    window.open_clear_data_dialog()
    window.clear_dialog.period_buttons[HOUR].click()
    window.clear_dialog.confirm_button.click()
    assert len(profile.listAllPermissions()) == 1
    assert window.clear_dialog.state == DONE

def test_unchecking_the_history_and_searches_keeps_them_and_clears_the_rest(make_window, site, storage):
    storage.add_typed("google.com")
    profile = create_private_profile()
    window = make_window(site, profile=profile)
    kind = QWebEnginePermission.PermissionType.Notifications
    profile.queryPermission(window.page.url(), kind).grant()
    window.open_clear_data_dialog()
    dialog = window.clear_dialog
    dialog.kind_buttons[HISTORY].click()
    dialog.kind_buttons[SEARCHES].click()
    dialog.confirm_button.click()
    assert len(storage.visits()) >= 2
    assert storage.typed() == ["google.com"]
    assert profile.listAllPermissions() == []
    assert dialog.body.text() == "Apagados: cookies, cache, permissões.\nPeríodo: Todo o período."

def test_choosing_only_the_permissions_leaves_the_history_alone(make_window, site, storage):
    profile = create_private_profile()
    window = make_window(site, profile=profile)
    kind = QWebEnginePermission.PermissionType.Notifications
    profile.queryPermission(window.page.url(), kind).grant()
    before = len(storage.visits())
    window.open_clear_data_dialog()
    dialog = window.clear_dialog
    for name in (HISTORY, SEARCHES, COOKIES, CACHE):
        dialog.kind_buttons[name].click()
    assert dialog.kinds == (PERMISSIONS,)
    dialog.confirm_button.click()
    assert profile.listAllPermissions() == []
    assert len(storage.visits()) == before

def test_a_failure_in_a_limited_period_is_named_and_the_rest_is_still_cleaned(make_window, site, storage, monkeypatch):
    window = make_window(site)

    def broken(since):
        raise RuntimeError("falha")

    monkeypatch.setattr(storage, "clear_typed_since", broken)
    window.open_clear_data_dialog()
    dialog = window.clear_dialog
    dialog.period_buttons[HOUR].click()
    dialog.confirm_button.click()
    assert dialog.state == FAILED
    assert "pesquisas recentes" in dialog.body.text()
    assert storage.visits() == []

def test_the_card_resizes_with_the_notes_and_stays_inside_the_window(make_window, site):
    window = make_window(site)
    window.open_clear_data_dialog()
    dialog = window.clear_dialog
    whole = dialog.height()
    dialog.kind_buttons[COOKIES].click()
    window._place_clear_dialog()
    assert dialog.height() < whole
    assert window._body.rect().contains(dialog.geometry())
    dialog.kind_buttons[COOKIES].click()
    window._place_clear_dialog()
    assert dialog.height() == whole

def test_a_short_window_keeps_the_card_inside_with_scrolling_choices(make_window, site):
    window = make_window(site)
    window.resize(900, 440)
    window.open_clear_data_dialog()
    QTest.qWait(300)
    dialog = window.clear_dialog
    assert window._body.rect().contains(dialog.geometry())
    assert dialog.scroll.verticalScrollBar().maximum() > 0
    assert dialog.confirm_button.isVisible()
    window.resize(1200, 900)
    QTest.qWait(300)
    assert window._body.rect().contains(dialog.geometry())
    assert dialog.scroll.verticalScrollBar().maximum() == 0

def test_the_confirm_button_stays_blocked_in_the_window_until_something_is_chosen(make_window, site, storage):
    window = make_window(site)
    before = len(storage.visits())
    window.open_clear_data_dialog()
    dialog = window.clear_dialog
    for name in ALL_KINDS:
        dialog.kind_buttons[name].click()
    dialog.confirm_button.click()
    QTest.qWait(100)
    assert dialog.state == CONFIRM
    assert len(storage.visits()) == before
