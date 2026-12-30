import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton
from guild.core.downloads import default_download_folder
from guild.core.settings import STARTUP_BLANK, STARTUP_RESTORE, Settings
from guild.ui import settings_dialog as module
from guild.ui.clear_data_dialog import MAX_WIDTH as CLEAR_MAX_WIDTH
from guild.ui.settings_dialog import (
    MAX_WIDTH,
    MIN_BODY_HEIGHT,
    MIN_WIDTH,
    ChoiceRow,
    SettingsDialog,
    pick_folder,
)
from guild.utils.constants import SEARCH_ENGINES
from guild.i18n import tr

def record(signal):
    calls = []
    signal.connect(lambda *args: calls.append(args))
    return calls

@pytest.fixture
def settings(app):
    store = Settings()
    yield store
    store.deleteLater()

@pytest.fixture
def chosen():
    return {"answer": None, "calls": []}

@pytest.fixture
def make_dialog(app, settings, chosen):
    made = []

    def make(private=False, logins=None):
        def choose(parent, start):
            chosen["calls"].append((parent, start))
            return chosen["answer"]

        widget = SettingsDialog(settings, private, choose_folder=choose, logins=logins)
        made.append(widget)
        return widget

    yield make
    for widget in made:
        widget.deleteLater()

@pytest.fixture
def dialog(make_dialog):
    return make_dialog()

def click(button):
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)

def test_the_dialog_starts_hidden_and_shows_the_current_choices(dialog, settings):
    assert not dialog.isVisible()
    assert dialog.startup_row.current == STARTUP_RESTORE
    assert dialog.search_row.current == "DuckDuckGo"
    assert dialog.folder_label.full_text == str(default_download_folder())
    assert not dialog.folder_reset_button.isVisibleTo(dialog)

def test_the_dialog_offers_every_documented_option(dialog):
    assert list(dialog.search_row.buttons) == list(SEARCH_ENGINES)
    assert [button.text() for button in dialog.startup_row.buttons.values()] == ["Última sessão", "Página em branco"]
    assert dialog.folder_button.text() == "Alterar…"
    assert dialog.clear_button.text() == "Limpar dados de navegação…"
    assert dialog.close_button.text() == "Fechar"
    assert dialog.title.text() == "Configurações"

def test_choosing_how_to_start_changes_the_setting(dialog, settings):
    dialog.show()
    click(dialog.startup_row.buttons[STARTUP_BLANK])
    assert settings.startup == STARTUP_BLANK
    assert dialog.startup_row.current == STARTUP_BLANK
    assert not dialog.startup_row.buttons[STARTUP_RESTORE].isChecked()
    click(dialog.startup_row.buttons[STARTUP_RESTORE])
    assert settings.startup == STARTUP_RESTORE
    assert dialog.startup_row.current == STARTUP_RESTORE

@pytest.mark.parametrize("name", ["Google", "Bing", "DuckDuckGo"])
def test_choosing_a_search_engine_changes_the_setting(dialog, settings, name):
    dialog.show()
    other = next(engine for engine in SEARCH_ENGINES if engine != name)
    click(dialog.search_row.buttons[other])
    assert settings.search_engine == other
    click(dialog.search_row.buttons[name])
    assert settings.search_engine == name
    assert dialog.search_row.current == name
    assert sum(button.isChecked() for button in dialog.search_row.buttons.values()) == 1

def test_clicking_the_chosen_option_again_keeps_it_chosen_and_changes_nothing(dialog, settings):
    dialog.show()
    changes = record(settings.changed)
    click(dialog.search_row.buttons["DuckDuckGo"])
    click(dialog.startup_row.buttons[STARTUP_RESTORE])
    assert changes == []
    assert dialog.search_row.buttons["DuckDuckGo"].isChecked()
    assert dialog.startup_row.buttons[STARTUP_RESTORE].isChecked()

def test_the_option_buttons_are_reachable_with_the_keyboard(dialog, settings):
    dialog.show()
    button = dialog.search_row.buttons["Bing"]
    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)
    assert settings.search_engine == "Bing"

def test_the_startup_choice_says_when_it_takes_effect(dialog):
    assert "próxima vez" in dialog.startup_note.text()

def test_choosing_a_folder_sets_it_and_offers_to_go_back(dialog, settings, chosen, tmp_path):
    dialog.show()
    chosen["answer"] = str(tmp_path / "Baixados")
    click(dialog.folder_button)
    assert settings.custom_download_folder() == tmp_path / "Baixados"
    assert dialog.folder_label.full_text == str(tmp_path / "Baixados")
    assert dialog.folder_label.toolTip() == str(tmp_path / "Baixados")
    assert dialog.folder_reset_button.isVisibleTo(dialog)

def test_the_folder_picker_starts_from_the_current_folder_inside_the_window(dialog, settings, chosen, tmp_path):
    dialog.show()
    settings.set_download_folder(tmp_path / "atual")
    click(dialog.folder_button)
    assert chosen["calls"] == [(dialog.window(), tmp_path / "atual")]

def test_cancelling_the_folder_picker_changes_nothing(dialog, settings, chosen):
    dialog.show()
    changes = record(settings.changed)
    chosen["answer"] = None
    click(dialog.folder_button)
    chosen["answer"] = ""
    click(dialog.folder_button)
    assert changes == []
    assert settings.custom_download_folder() is None

def test_cancelling_the_folder_picker_raises_nothing(dialog, settings, chosen):
    chosen["answer"] = None
    dialog._pick_folder()
    chosen["answer"] = ""
    dialog._pick_folder()
    assert settings.custom_download_folder() is None

def test_going_back_to_the_default_folder(dialog, settings, tmp_path):
    dialog.show()
    settings.set_download_folder(tmp_path / "Baixados")
    assert dialog.folder_reset_button.isVisibleTo(dialog)
    click(dialog.folder_reset_button)
    assert settings.custom_download_folder() is None
    assert dialog.folder_label.full_text == str(default_download_folder())
    assert not dialog.folder_reset_button.isVisibleTo(dialog)

def test_a_change_made_elsewhere_updates_the_open_dialog(dialog, settings, tmp_path):
    dialog.show()
    settings.set_search_engine("Google")
    settings.set_startup(STARTUP_BLANK)
    settings.set_download_folder(tmp_path / "outra")
    assert dialog.search_row.current == "Google"
    assert dialog.startup_row.current == STARTUP_BLANK
    assert dialog.folder_label.full_text == str(tmp_path / "outra")
    assert dialog.folder_reset_button.isVisibleTo(dialog)

def test_a_change_made_while_the_dialog_is_hidden_is_shown_when_it_opens(dialog, settings):
    settings.set_search_engine("Bing")
    assert dialog.search_row.current == "Bing"
    dialog.refresh()
    assert dialog.search_row.current == "Bing"

def test_a_long_folder_is_shortened_but_keeps_the_full_text_in_the_tip(dialog, settings, tmp_path):
    long_folder = tmp_path / ("pasta-" * 30) / "arquivos-baixados"
    settings.set_download_folder(long_folder)
    dialog.fit_to(MAX_WIDTH)
    dialog.show()
    QTest.qWait(50)
    assert dialog.folder_label.full_text == str(long_folder)
    assert dialog.folder_label.toolTip() == str(long_folder)
    assert dialog.folder_label.text() != str(long_folder)
    assert dialog.folder_label.width() <= dialog.width()
    assert dialog.folder_label.text().endswith("arquivos-baixados")

def test_clearing_data_is_requested_from_the_privacy_button(dialog):
    dialog.show()
    requested = record(dialog.clear_data_requested)
    click(dialog.clear_button)
    assert len(requested) == 1

def test_a_private_window_cannot_clear_data_from_here(make_dialog):
    private = make_dialog(private=True)
    private.show()
    requested = record(private.clear_data_requested)
    assert not private.clear_button.isEnabled()
    assert private.clear_button.toolTip() == tr("settings.privacy.clear_private_tip")
    click(private.clear_button)
    assert requested == []

def test_saved_passwords_are_requested_from_the_privacy_button(dialog):
    dialog.show()
    requested = record(dialog.logins_requested)
    assert dialog.logins_button.text() == tr("settings.privacy.logins")
    click(dialog.logins_button)
    assert len(requested) == 1

def test_a_private_window_cannot_open_the_saved_passwords(make_dialog):
    private = make_dialog(private=True)
    private.show()
    requested = record(private.logins_requested)
    assert not private.logins_button.isEnabled()
    assert private.logins_button.toolTip() == tr("settings.privacy.clear_private_tip")
    click(private.logins_button)
    assert requested == []

def test_a_normal_window_can_open_the_saved_passwords_and_has_no_tip(dialog):
    assert dialog.logins_button.isEnabled()
    assert dialog.logins_button.toolTip() == ""

def test_a_window_without_saved_passwords_disables_the_button_with_a_tip(make_dialog):
    off = make_dialog(logins=False)
    off.show()
    requested = record(off.logins_requested)
    assert not off.logins_button.isEnabled()
    assert off.logins_button.toolTip() == tr("panel.unavailable")
    click(off.logins_button)
    assert requested == []

def test_a_normal_window_can_clear_data_and_has_no_tip(dialog):
    assert dialog.clear_button.isEnabled()
    assert dialog.clear_button.toolTip() == ""

def test_a_private_window_can_still_change_the_preferences(make_dialog, settings):
    private = make_dialog(private=True)
    private.show()
    click(private.search_row.buttons["Bing"])
    assert settings.search_engine == "Bing"

def test_the_close_button_and_escape_dismiss(dialog):
    dialog.show()
    dismissed = record(dialog.dismissed)
    click(dialog.close_button)
    assert len(dismissed) == 1
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert len(dismissed) == 2

def test_other_keys_do_not_dismiss(dialog):
    dialog.show()
    dismissed = record(dialog.dismissed)
    QTest.keyClick(dialog, Qt.Key.Key_A)
    QTest.keyClick(dialog, Qt.Key.Key_Return)
    assert dismissed == []

def test_the_default_focus_is_on_the_close_button(dialog):
    dialog.show()
    dialog.focus_default()
    assert dialog.focusWidget() is dialog.close_button

def test_the_card_is_as_wide_as_the_clear_data_card(dialog):
    dialog.fit_to(10_000)
    assert dialog.width() == CLEAR_MAX_WIDTH

def test_the_width_follows_the_space_available(dialog):
    dialog.fit_to(10_000)
    assert dialog.width() == MAX_WIDTH
    dialog.fit_to(MAX_WIDTH + 1)
    assert dialog.width() == MAX_WIDTH
    dialog.fit_to(MAX_WIDTH - 1)
    assert dialog.width() == MAX_WIDTH - 1
    dialog.fit_to(MIN_WIDTH + 1)
    assert dialog.width() == MIN_WIDTH + 1
    dialog.fit_to(MIN_WIDTH - 1)
    assert dialog.width() == MIN_WIDTH
    dialog.fit_to(0)
    assert dialog.width() == MIN_WIDTH

def test_the_height_does_not_depend_on_the_width_or_on_the_choices(dialog, settings, tmp_path):
    dialog.fit_to(MAX_WIDTH)
    reference = dialog.height()
    dialog.fit_to(MIN_WIDTH)
    assert dialog.height() == reference
    settings.set_download_folder(tmp_path / "x")
    dialog.fit_to(MAX_WIDTH)
    assert dialog.height() == reference

@pytest.mark.parametrize("width", [MIN_WIDTH, 380, MAX_WIDTH])
@pytest.mark.parametrize("custom", [False, True])
def test_nothing_is_clipped_and_the_height_fits_exactly(dialog, settings, tmp_path, width, custom):
    if custom:
        settings.set_download_folder(tmp_path / ("longa-" * 12) / "pasta")
    dialog.fit_to(width)
    dialog.show()
    QTest.qWait(50)
    inside = dialog.contentsRect()
    children = [
        dialog.title,
        dialog.theme_row,
        dialog.language_row,
        dialog.language_note,
        dialog.scale_row,
        dialog.scale_note,
        dialog.startup_row,
        dialog.startup_note,
        dialog.search_row,
        dialog.folder_label,
        dialog.folder_button,
        dialog.clear_button,
        dialog.logins_button,
        dialog.close_button,
    ]
    if custom:
        children.append(dialog.folder_reset_button)
    for child in children:
        rect = QRect(child.mapTo(dialog, child.rect().topLeft()), child.size())
        assert inside.contains(rect), child.objectName() or child.metaObject().className()
    for row in (dialog.theme_row, dialog.language_row, dialog.startup_row, dialog.search_row):
        for button in row.buttons.values():
            assert button.width() >= button.sizeHint().width()
            assert button.height() == 32
    for fixed in (dialog.title, dialog.close_button):
        assert fixed.height() >= fixed.sizeHint().height()
    assert dialog.scroll.height() == dialog.body.layout().sizeHint().height()
    assert dialog.contentsRect().height() == dialog.layout().minimumSize().height()
    margins = dialog.layout().contentsMargins()
    bottom = dialog.close_button.mapTo(dialog, dialog.close_button.rect().bottomLeft()).y()
    assert inside.bottom() - bottom == margins.bottom()
    top = dialog.title.mapTo(dialog, dialog.title.rect().topLeft()).y()
    assert top - inside.top() == margins.top()

def natural_height(dialog):
    dialog.fit_to(MAX_WIDTH)
    return dialog.height()

def test_without_a_height_limit_the_whole_body_shows(dialog):
    dialog.fit_to(MAX_WIDTH, None)
    assert dialog.scroll.height() == dialog.body.layout().sizeHint().height()
    assert dialog.height() == natural_height(dialog)

def test_plenty_of_height_changes_nothing(dialog):
    reference = natural_height(dialog)
    dialog.fit_to(MAX_WIDTH, 10_000)
    assert dialog.height() == reference
    assert dialog.scroll.height() == dialog.body.layout().sizeHint().height()

def test_the_height_limit_is_exact(dialog):
    reference = natural_height(dialog)
    body = dialog.scroll.height()
    dialog.fit_to(MAX_WIDTH, reference)
    assert dialog.height() == reference
    assert dialog.scroll.height() == body
    dialog.fit_to(MAX_WIDTH, reference - 1)
    assert dialog.height() == reference - 1
    assert dialog.scroll.height() == body - 1
    dialog.fit_to(MAX_WIDTH, reference + 1)
    assert dialog.height() == reference

def test_a_short_space_shrinks_only_the_body(dialog):
    reference = natural_height(dialog)
    body = dialog.scroll.height()
    dialog.fit_to(MAX_WIDTH, 300)
    assert dialog.height() == 300
    assert dialog.scroll.height() == body - (reference - 300)
    assert dialog.width() == MAX_WIDTH

def test_the_body_never_gets_smaller_than_the_minimum(dialog):
    for height in (0, 1, 50):
        dialog.fit_to(MAX_WIDTH, height)
        assert dialog.scroll.height() == MIN_BODY_HEIGHT
    reference = natural_height(dialog)
    dialog.fit_to(MAX_WIDTH, 0)
    assert dialog.height() == reference - (dialog.body.layout().sizeHint().height() - MIN_BODY_HEIGHT)

def test_growing_the_space_again_gives_the_body_back(dialog):
    reference = natural_height(dialog)
    dialog.fit_to(MAX_WIDTH, 250)
    dialog.fit_to(MAX_WIDTH, 10_000)
    assert dialog.height() == reference

def test_the_body_scrolls_vertically_only(dialog):
    assert dialog.scroll.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert dialog.scroll.widget() is dialog.body
    assert dialog.scroll.widgetResizable()

def test_scrolling_reaches_every_control_when_the_space_is_short(dialog, settings, tmp_path):
    settings.set_download_folder(tmp_path / "x")
    dialog.fit_to(MAX_WIDTH, 260)
    dialog.show()
    QTest.qWait(80)
    bar = dialog.scroll.verticalScrollBar()
    assert bar.maximum() > 0
    viewport = dialog.scroll.viewport()
    seen = set()
    controls = {
        "startup": dialog.startup_row,
        "search": dialog.search_row,
        "folder": dialog.folder_button,
        "clear": dialog.clear_button,
        "logins": dialog.logins_button,
    }
    steps = list(range(0, bar.maximum(), max(1, bar.pageStep() // 2))) + [bar.maximum()]
    for value in steps:
        bar.setValue(value)
        QTest.qWait(10)
        for name, widget in controls.items():
            rect = QRect(widget.mapTo(viewport, widget.rect().topLeft()), widget.size())
            if viewport.rect().contains(rect):
                seen.add(name)
    assert seen == set(controls)

def test_the_title_and_the_close_button_stay_put_while_the_body_scrolls(dialog):
    dialog.fit_to(MAX_WIDTH, 260)
    dialog.show()
    QTest.qWait(80)
    title = dialog.title.mapTo(dialog, dialog.title.rect().topLeft())
    close = dialog.close_button.mapTo(dialog, dialog.close_button.rect().topLeft())
    dialog.scroll.verticalScrollBar().setValue(dialog.scroll.verticalScrollBar().maximum())
    QTest.qWait(30)
    assert dialog.title.mapTo(dialog, dialog.title.rect().topLeft()) == title
    assert dialog.close_button.mapTo(dialog, dialog.close_button.rect().topLeft()) == close
    inside = dialog.contentsRect()
    assert inside.contains(QRect(close, dialog.close_button.size()))

def test_the_dialog_with_a_short_space_stays_inside_its_limit(dialog):
    dialog.fit_to(MAX_WIDTH, 280)
    dialog.show()
    QTest.qWait(50)
    assert dialog.height() == 280
    assert dialog.rect().contains(dialog.close_button.mapTo(dialog, dialog.close_button.rect().bottomRight()))

def test_the_choice_row_reports_nothing_chosen_until_one_is_set(app):
    row = ChoiceRow({"a": "A", "b": "B"})
    assert row.current is None
    row.set_current("b")
    assert row.current == "b"
    row.set_current("a")
    assert row.current == "a"
    assert not row.buttons["b"].isChecked()
    row.deleteLater()

def test_the_choice_row_announces_only_real_clicks(app):
    row = ChoiceRow({"a": "A", "b": "B"})
    row.show()
    chosen = record(row.chosen)
    row.set_current("a")
    assert chosen == []
    click(row.buttons["b"])
    assert chosen == [("b",)]
    row.deleteLater()

def test_the_default_folder_picker_asks_qt_and_treats_cancel_as_none(app, monkeypatch, tmp_path):
    calls = []
    answers = iter(["/escolhida", ""])

    def fake(parent, title, start):
        calls.append((parent, title, start))
        return next(answers)

    monkeypatch.setattr(module.QFileDialog, "getExistingDirectory", staticmethod(fake))
    assert pick_folder(None, tmp_path) == "/escolhida"
    assert pick_folder(None, tmp_path) is None
    assert calls == [(None, tr("settings.downloads.picker"), str(tmp_path)), (None, tr("settings.downloads.picker"), str(tmp_path))]

def test_the_dialog_uses_the_default_picker_when_none_is_given(app, settings):
    widget = SettingsDialog(settings)
    assert widget._choose_folder is pick_folder
    widget.deleteLater()

def test_every_button_is_a_push_button_that_never_becomes_the_default(dialog):
    buttons = dialog.findChildren(QPushButton)
    assert len(buttons) == 2 + 3 + 3 + 3 + 3 + 4 + 1
    assert all(not button.autoDefault() for button in buttons)
