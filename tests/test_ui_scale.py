import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

import os
from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QLabel, QWidget
from guild import i18n
from guild.core.settings import DEFAULT_SCALE, KEY_SCALE, SCALES, Settings
from guild.ui import scaling, theme
from guild.ui.browser_page import BrowserPage
from guild.ui.main_window import MainWindow
from guild.ui.settings_dialog import COMPACT_WIDTH, MIN_WIDTH, SettingsDialog
from tests.helpers import show_and_settle, wait_until

EVERY_SCALE = pytest.mark.parametrize("percent", SCALES)

def write_conf(path, value):
    path.write_text(f"[appearance]\nscale={value}\n", encoding="utf-8")

@pytest.fixture
def clean_env(monkeypatch):
    monkeypatch.setenv(scaling.ENV_VAR, "unset")
    monkeypatch.delenv(scaling.ENV_VAR)
    return monkeypatch

def test_the_scales_on_offer_are_the_documented_ones():
    assert SCALES == (100, 125, 150)
    assert 90 not in SCALES
    assert DEFAULT_SCALE == 100
    assert DEFAULT_SCALE in SCALES

def test_the_scale_starts_at_one_hundred_percent(app):
    assert Settings().ui_scale == 100

@EVERY_SCALE
def test_every_scale_on_offer_is_accepted_and_remembered(app, tmp_path, percent):
    path = tmp_path / "guild.conf"
    first = Settings(path)
    first.set_ui_scale(percent)
    assert first.ui_scale == percent
    assert Settings(path).ui_scale == percent

def test_the_scale_is_saved_under_the_appearance_group(app, tmp_path):
    path = tmp_path / "guild.conf"
    Settings(path).set_ui_scale(125)
    store = QSettings(str(path), QSettings.Format.IniFormat)
    assert KEY_SCALE == "appearance/scale"
    assert store.value(KEY_SCALE) == "125"

def test_the_scale_works_without_a_file(app):
    settings = Settings()
    settings.set_ui_scale(150)
    assert settings.ui_scale == 150

@pytest.mark.parametrize("stored", ["abc", "90", "110", "0", "-100", "", "125.5", "1e2", "1.25", "10000"])
def test_an_unusable_stored_scale_falls_back_to_one_hundred(app, tmp_path, stored):
    path = tmp_path / "guild.conf"
    write_conf(path, stored)
    assert Settings(path).ui_scale == 100

@pytest.mark.parametrize("value", [90, 110, 0, -100, 200, 1.25, 125.0, "125", None, True, False])
def test_an_unknown_scale_is_refused(app, value):
    settings = Settings()
    with pytest.raises(ValueError):
        settings.set_ui_scale(value)
    assert settings.ui_scale == 100

def test_choosing_the_same_scale_again_changes_nothing(app):
    settings = Settings()
    seen = []
    settings.changed.connect(seen.append)
    settings.set_ui_scale(100)
    assert seen == []
    settings.set_ui_scale(125)
    settings.set_ui_scale(125)
    assert seen == [KEY_SCALE]

def test_changing_the_scale_does_not_touch_the_other_settings(app, tmp_path):
    settings = Settings(tmp_path / "guild.conf")
    settings.set_theme("dark")
    settings.set_language("en")
    settings.set_ui_scale(150)
    assert settings.theme == "dark"
    assert settings.language == "en"
    assert settings.startup == "restore"

@pytest.mark.parametrize("percent, expected", [(125, "1.25"), (150, "1.5")])
def test_the_saved_scale_is_handed_to_qt_before_the_app_starts(clean_env, tmp_path, percent, expected):
    path = tmp_path / "guild.conf"
    write_conf(path, percent)
    assert scaling.prepare(path) == percent / 100
    assert os.environ[scaling.ENV_VAR] == expected
    assert scaling.active() == percent / 100
    assert scaling.page_zoom() == pytest.approx(100 / percent)

def test_one_hundred_percent_leaves_qt_alone(clean_env, tmp_path):
    path = tmp_path / "guild.conf"
    write_conf(path, 100)
    assert scaling.prepare(path) == 1.0
    assert scaling.ENV_VAR not in os.environ
    assert scaling.active() == 1.0
    assert scaling.page_zoom() == 1.0

def test_a_missing_file_leaves_qt_alone(clean_env, tmp_path):
    assert scaling.prepare(tmp_path / "nope" / "guild.conf") == 1.0
    assert scaling.ENV_VAR not in os.environ

def test_a_saved_ninety_percent_from_an_older_version_leaves_qt_alone(clean_env, tmp_path):
    path = tmp_path / "guild.conf"
    write_conf(path, 90)
    assert scaling.prepare(path) == 1.0
    assert scaling.ENV_VAR not in os.environ
    assert scaling.active() == 1.0
    assert scaling.page_zoom() == 1.0

def test_a_saved_ninety_percent_is_shown_and_kept_as_one_hundred(app, tmp_path):
    path = tmp_path / "guild.conf"
    write_conf(path, 90)
    settings = Settings(path)
    assert settings.ui_scale == 100
    settings.set_ui_scale(125)
    assert Settings(path).ui_scale == 125

def test_the_dialog_has_no_ninety_percent_button(make_dialog):
    settings = Settings()
    dialog = make_dialog(settings=settings)
    assert "90" not in dialog.scale_row.buttons
    assert all("90" not in button.text() for button in dialog.scale_row.buttons.values())

def test_an_unusable_saved_scale_leaves_qt_alone(clean_env, tmp_path):
    path = tmp_path / "guild.conf"
    write_conf(path, "banana")
    assert scaling.prepare(path) == 1.0
    assert scaling.ENV_VAR not in os.environ

def test_a_scale_set_in_the_environment_wins_over_the_saved_one(monkeypatch, tmp_path):
    monkeypatch.setenv(scaling.ENV_VAR, "2")
    path = tmp_path / "guild.conf"
    write_conf(path, 150)
    assert scaling.prepare(path) == 1.0
    assert os.environ[scaling.ENV_VAR] == "2"
    assert scaling.page_zoom() == 1.0

def test_preparing_twice_follows_the_latest_file(clean_env, tmp_path):
    path = tmp_path / "guild.conf"
    write_conf(path, 150)
    assert scaling.prepare(path) == 1.5
    clean_env.delenv(scaling.ENV_VAR)
    other = tmp_path / "other.conf"
    write_conf(other, 100)
    assert scaling.prepare(other) == 1.0
    assert scaling.active() == 1.0

def test_pages_are_not_zoomed_at_one_hundred_percent(app):
    page = BrowserPage()
    assert page.zoomFactor() == 1.0
    page.deleteLater()

@pytest.mark.parametrize("active, expected", [(1.5, 1 / 1.5), (1.25, 1 / 1.25)])
def test_pages_are_zoomed_the_opposite_way_so_they_keep_their_size(app, active, expected):
    scaling.set_active(active)
    page = BrowserPage()
    assert page.zoomFactor() == pytest.approx(expected)
    page.deleteLater()

def test_the_page_zoom_survives_navigation_and_error_pages(app, tmp_path):
    scaling.set_active(1.5)
    view = QWebEngineView()
    page = BrowserPage()
    view.setPage(page)
    view.resize(600, 400)
    view.show()
    one = tmp_path / "one.html"
    one.write_text("<!doctype html><title>One</title><p>one</p>", encoding="utf-8")
    two = tmp_path / "two.html"
    two.write_text("<!doctype html><title>Two</title><p>two</p>", encoding="utf-8")
    view.setUrl(QUrl.fromLocalFile(str(one)))
    assert wait_until(lambda: page.title() == "One")
    assert page.zoomFactor() == pytest.approx(1 / 1.5)
    view.setUrl(QUrl.fromLocalFile(str(two)))
    assert wait_until(lambda: page.title() == "Two")
    assert page.zoomFactor() == pytest.approx(1 / 1.5)
    view.deleteLater()

@pytest.mark.parametrize(
    "active, size",
    [(1.0, (1200, 800)), (1.5, (800, 533)), (1.25, (960, 640))],
)
def test_the_first_window_keeps_its_size_on_screen(app, active, size):
    scaling.set_active(active)
    window = MainWindow()
    assert (window.width(), window.height()) == size
    window.close()

def test_every_page_of_a_window_is_zoomed_the_same_way(app):
    scaling.set_active(1.25)
    window = MainWindow()
    show_and_settle(window)
    window.manager.open_page("about:blank")
    window.manager.open_page("about:blank")
    pages = [window.manager.page_of(node.id) for node in window.manager.graph.nodes()]
    assert len(pages) >= 3
    assert all(page.zoomFactor() == pytest.approx(1 / 1.25) for page in pages)
    window.close()

@pytest.fixture
def make_dialog(app):
    made = []

    def make(code="pt-BR", settings=None):
        i18n.set_language(code)
        dialog = SettingsDialog(settings or Settings())
        made.append(dialog)
        return dialog

    yield make
    for dialog in made:
        dialog.deleteLater()

def test_the_dialog_offers_the_three_scales_with_the_current_one_chosen(make_dialog):
    dialog = make_dialog()
    assert list(dialog.scale_row.buttons) == ["100", "125", "150"]
    assert [button.text() for button in dialog.scale_row.buttons.values()] == ["100%", "125%", "150%"]
    assert dialog.scale_row.current == "100"

@EVERY_SCALE
def test_the_dialog_starts_on_the_saved_scale(make_dialog, percent):
    settings = Settings()
    settings.set_ui_scale(percent)
    assert make_dialog(settings=settings).scale_row.current == str(percent)

@EVERY_SCALE
def test_clicking_a_scale_saves_it(make_dialog, percent):
    settings = Settings()
    settings.set_ui_scale(125 if percent != 125 else 150)
    dialog = make_dialog(settings=settings)
    QTest.mouseClick(dialog.scale_row.buttons[str(percent)], Qt.MouseButton.LeftButton)
    assert settings.ui_scale == percent

def test_the_dialog_follows_a_change_made_elsewhere(make_dialog):
    settings = Settings()
    dialog = make_dialog(settings=settings)
    settings.set_ui_scale(125)
    assert dialog.scale_row.current == "125"

def test_choosing_a_scale_waits_for_the_next_start(make_dialog):
    scaling.set_active(1.0)
    settings = Settings()
    dialog = make_dialog(settings=settings)
    dialog.scale_row.buttons["150"].click()
    assert settings.ui_scale == 150
    assert scaling.active() == 1.0
    assert dialog.scale_note.text() == i18n.tr("settings.applies_next_start")

def test_the_scale_buttons_are_compact_and_their_text_fits(make_dialog):
    theme.apply("light")
    dialog = make_dialog()
    dialog.fit_to(MIN_WIDTH)
    dialog.show()
    QTest.qWait(50)
    for button in dialog.scale_row.buttons.values():
        assert button.width() == COMPACT_WIDTH
        assert button.property("compact") is True
        assert button.fontMetrics().horizontalAdvance(button.text()) <= button.width() - 14
    other = dialog.theme_row.buttons["light"]
    assert other.property("compact") is None

def test_the_compact_buttons_have_their_own_tighter_padding():
    for mode in ("light", "dark"):
        theme.apply(mode)
        rules = theme.stylesheet()
        assert 'QPushButton#SettingsChoice[compact="true"] { padding: 6px 6px; }' in rules

def test_the_scale_row_fits_the_narrowest_card(make_dialog):
    dialog = make_dialog()
    dialog.fit_to(MIN_WIDTH)
    dialog.show()
    QTest.qWait(50)
    viewport = dialog.scroll.viewport().width()
    assert dialog.scale_row.sizeHint().width() <= viewport
    assert dialog.body.width() == viewport

@pytest.mark.parametrize("code", ["pt-BR", "en", "es"])
def test_the_scale_texts_follow_the_language(make_dialog, code):
    dialog = make_dialog(code)
    assert dialog.scale_row.toolTip() == i18n.CATALOGS[code]["settings.scale.tip"]
    assert i18n.CATALOGS[code]["settings.scale.heading"] in [
        label.text() for label in dialog.findChildren(QLabel)
    ]

def test_the_texts_say_that_only_the_interface_changes():
    assert "páginas" in i18n.CATALOGS["pt-BR"]["settings.scale.tip"]
    assert "pages" in i18n.CATALOGS["en"]["settings.scale.tip"]
    assert "páginas" in i18n.CATALOGS["es"]["settings.scale.tip"]

def test_the_dialog_is_a_widget_in_the_window(app):
    window = MainWindow()
    assert isinstance(window.settings_dialog.scale_row, QWidget)
    window.close()
