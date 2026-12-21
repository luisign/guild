import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

import gc

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QLabel, QPushButton
from guild.core.settings import (
    DEFAULT_THEME,
    KEY_THEME,
    THEME_DARK,
    THEME_LIGHT,
    THEME_MODES,
    THEME_SYSTEM,
    STARTUP_BLANK,
    Settings,
)
from guild.ui import error_pages, icons, theme
from guild.ui.appearance import Appearance, system_scheme_name
from guild.ui.settings_dialog import THEME_HEADING, THEME_LABELS, SettingsDialog
from guild.ui.theme import PALETTE, blend, contrast_ratio, stylesheet

BOTH = pytest.mark.parametrize("name", ["light", "dark"])

def palette_of(name):
    return theme.LIGHT if name == "light" else theme.DARK

def dominant(pixmap) -> QColor:
    image = pixmap.toImage()
    best = QColor()
    best_alpha = -1
    for y in range(image.height()):
        for x in range(image.width()):
            color = QColor(image.pixel(x, y))
            alpha = QColor.fromRgba(image.pixel(x, y)).alpha()
            if alpha > best_alpha:
                best_alpha = alpha
                best = QColor(color)
    return best

def same(color: QColor, expected: str, tolerance: int = 12) -> bool:
    target = QColor(expected)
    return all(
        abs(a - b) <= tolerance
        for a, b in ((color.red(), target.red()), (color.green(), target.green()), (color.blue(), target.blue()))
    )

@pytest.fixture
def spy_changes():
    spy = QSignalSpy(theme.notifier.changed)
    return spy

def test_apply_rejects_unknown_names():
    with pytest.raises(ValueError):
        theme.apply("sepia")

def test_light_is_the_default_and_apply_reports_changes():
    assert theme.current() == "light"
    assert not theme.is_dark()
    assert theme.apply("light") is False
    assert theme.apply("dark") is True
    assert theme.current() == "dark"
    assert theme.is_dark()
    assert theme.apply("dark") is False

def test_apply_updates_the_palette_in_place_so_early_imports_follow():
    reference = PALETTE
    theme.apply("dark")
    assert reference is theme.PALETTE
    assert reference == theme.DARK
    assert reference["background"] == "#171716"
    theme.apply("light")
    assert reference == theme.LIGHT
    assert reference["background"] == "#FAFAF8"

def test_apply_switches_the_painting_constants_too():
    assert theme.GLASS_ALPHA == 184
    assert theme.GLASS_RGB == (255, 255, 255)
    assert theme.OVERLAY_RGB == (23, 23, 23)
    theme.apply("dark")
    assert theme.GLASS_ALPHA == 240
    assert theme.GLASS_RGB == (44, 44, 42)
    assert theme.OVERLAY_RGB == (255, 255, 255)
    assert theme.SHADOW_ALPHA == 70
    theme.apply("light")
    assert theme.GLASS_ALPHA == 184
    assert theme.SHADOW_ALPHA == 20
    assert theme.OVERLAY_RGB == (23, 23, 23)

def test_the_notifier_fires_once_per_real_change(spy_changes):
    theme.apply("dark")
    assert spy_changes.count() == 1
    theme.apply("dark")
    assert spy_changes.count() == 1
    theme.apply("light")
    assert spy_changes.count() == 2

def test_a_rejected_name_changes_nothing(spy_changes):
    with pytest.raises(ValueError):
        theme.apply("nope")
    assert spy_changes.count() == 0
    assert theme.PALETTE == theme.LIGHT

def test_both_palettes_define_exactly_the_same_keys():
    assert set(theme.LIGHT) == set(theme.DARK)
    for table in (theme.LIGHT, theme.DARK):
        assert all(value.startswith("#") and len(value) == 7 for value in table.values())

def test_the_two_palettes_really_differ():
    assert contrast_ratio(theme.LIGHT["background"], theme.DARK["background"]) > 10
    assert contrast_ratio(theme.LIGHT["text"], theme.DARK["text"]) > 10

@BOTH
@pytest.mark.parametrize("background", ["surface", "background", "gradient_top", "gradient_bottom"])
def test_main_text_and_icons_are_legible_in_both_themes(name, background):
    colors = palette_of(name)
    assert contrast_ratio(colors["text"], colors[background]) >= 7.0
    assert contrast_ratio(colors["icon"], colors[background]) >= 7.0

@BOTH
@pytest.mark.parametrize("background", ["surface", "background", "gradient_top", "gradient_bottom"])
def test_secondary_text_passes_aa_in_both_themes(name, background):
    colors = palette_of(name)
    assert contrast_ratio(colors["text_secondary"], colors[background]) >= 4.5

@BOTH
@pytest.mark.parametrize("key, alpha", [("secure", 0.10), ("insecure", 0.11), ("error", 0.10)])
def test_security_badges_are_legible_on_their_tint_in_both_themes(name, key, alpha):
    colors = palette_of(name)
    tinted = blend(colors[key], alpha, colors["surface"])
    assert contrast_ratio(colors[key], tinted) >= 4.5

@BOTH
def test_accent_and_borders_are_visible_in_both_themes(name):
    colors = palette_of(name)
    assert contrast_ratio(colors["accent"], colors["surface"]) >= 3.0
    assert contrast_ratio(colors["border_strong"], colors["surface"]) >= 1.8
    assert contrast_ratio(colors["map_line"], colors["background"]) >= 3.0

@BOTH
def test_text_stays_legible_on_glass_even_over_a_white_web_page(name):
    theme.apply(name)
    colors = palette_of(name)
    red, green, blue = theme.GLASS_RGB
    glass = "#{:02X}{:02X}{:02X}".format(red, green, blue)
    worst = min(
        (blend(glass, alpha / 255, "#FFFFFF") for alpha in (theme.GLASS_TOP_ALPHA, theme.GLASS_ALPHA)),
        key=lambda value: contrast_ratio(colors["text_secondary"], value),
    )
    assert contrast_ratio(colors["text"], worst) >= 7.0
    assert contrast_ratio(colors["icon"], worst) >= 7.0
    assert contrast_ratio(colors["text_secondary"], worst) >= 4.5

@BOTH
def test_disabled_icons_stay_visible_but_quieter(name):
    colors = palette_of(name)
    quiet = contrast_ratio(colors["icon_disabled"], colors["surface"])
    assert 1.8 <= quiet < contrast_ratio(colors["icon"], colors["surface"])

@BOTH
def test_white_on_the_close_button_hover_is_legible(name):
    assert contrast_ratio("#FFFFFF", palette_of(name)["danger"]) >= 4.5

@BOTH
def test_hover_and_pressed_fills_keep_text_legible(name):
    colors = palette_of(name)
    for key in ("hover", "pressed"):
        assert contrast_ratio(colors["text"], colors[key]) >= 7.0
        assert contrast_ratio(colors["icon"], colors[key]) >= 7.0

@BOTH
@pytest.mark.parametrize("effects", [True, False])
def test_the_stylesheet_follows_the_active_theme(name, effects):
    theme.apply(name)
    qss = stylesheet(effects=effects)
    colors = palette_of(name)
    other = theme.DARK if name == "light" else theme.LIGHT
    key = "gradient_top" if effects else "background"
    assert colors[key] in qss
    assert other[key] not in qss
    assert colors["danger"] in qss
    if not effects:
        assert "rgba(" not in qss
        assert colors["hover"] in qss and colors["pressed"] in qss

def test_the_dark_effects_stylesheet_hovers_with_a_light_overlay():
    theme.apply("dark")
    assert "rgba(255, 255, 255" in stylesheet(effects=True)
    theme.apply("light")
    assert "rgba(23, 23, 23" in stylesheet(effects=True)

@BOTH
def test_the_application_palette_uses_the_theme_colors(name):
    theme.apply(name)
    palette = theme.application_palette()
    colors = palette_of(name)
    assert palette.color(QPalette.ColorRole.Window) == QColor(colors["background"])
    assert palette.color(QPalette.ColorRole.Base) == QColor(colors["surface"])
    assert palette.color(QPalette.ColorRole.Text) == QColor(colors["text"])
    assert palette.color(QPalette.ColorRole.WindowText) == QColor(colors["text"])
    assert palette.color(QPalette.ColorRole.PlaceholderText) == QColor(colors["text_secondary"])

def test_the_settings_default_to_following_the_system():
    store = Settings()
    assert DEFAULT_THEME == THEME_SYSTEM
    assert store.theme == THEME_SYSTEM
    assert THEME_MODES == (THEME_SYSTEM, THEME_LIGHT, THEME_DARK)
    store.deleteLater()

def test_choosing_a_theme_is_stored_and_announced():
    store = Settings()
    spy = QSignalSpy(store.changed)
    store.set_theme(THEME_DARK)
    assert store.theme == THEME_DARK
    assert [spy.at(i)[0] for i in range(spy.count())] == [KEY_THEME]
    store.set_theme(THEME_DARK)
    assert spy.count() == 1
    store.deleteLater()

def test_an_unknown_theme_is_refused_and_a_bad_stored_value_falls_back(tmp_path):
    store = Settings(tmp_path / "settings.ini")
    with pytest.raises(ValueError):
        store.set_theme("sepia")
    store._write(KEY_THEME, "sepia")
    assert store.theme == THEME_SYSTEM
    store.deleteLater()

def test_the_theme_choice_survives_a_restart(tmp_path):
    path = tmp_path / "settings.ini"
    first = Settings(path)
    first.set_theme(THEME_LIGHT)
    first.deleteLater()
    assert Settings(path).theme == THEME_LIGHT

@pytest.fixture
def settings(app):
    store = Settings()
    yield store
    store.deleteLater()

@pytest.fixture
def dialog(app, settings):
    widget = SettingsDialog(settings)
    yield widget
    widget.deleteLater()

def test_the_dialog_has_an_appearance_section_with_three_choices(dialog):
    assert THEME_HEADING == "Aparência"
    assert [button.text() for button in dialog.theme_row.buttons.values()] == ["Sistema", "Claro", "Escuro"]
    assert list(dialog.theme_row.buttons) == [THEME_SYSTEM, THEME_LIGHT, THEME_DARK]
    assert THEME_LABELS[THEME_DARK] == "Escuro"
    headings = [label.text() for label in dialog.findChildren(QLabel) if label.objectName() == "SettingsHeading"]
    assert headings[0] == "Aparência"

def test_the_dialog_starts_on_the_stored_theme(app):
    store = Settings()
    store.set_theme(THEME_DARK)
    widget = SettingsDialog(store)
    assert widget.theme_row.current == THEME_DARK
    widget.deleteLater()
    store.deleteLater()

def test_clicking_a_theme_changes_the_setting(dialog, settings):
    dialog.show()
    QTest.mouseClick(dialog.theme_row.buttons[THEME_DARK], Qt.MouseButton.LeftButton)
    assert settings.theme == THEME_DARK
    assert dialog.theme_row.current == THEME_DARK
    QTest.mouseClick(dialog.theme_row.buttons[THEME_LIGHT], Qt.MouseButton.LeftButton)
    assert settings.theme == THEME_LIGHT
    assert sum(button.isChecked() for button in dialog.theme_row.buttons.values()) == 1

def test_the_dialog_follows_a_theme_changed_elsewhere(dialog, settings):
    settings.set_theme(THEME_DARK)
    dialog.refresh()
    assert dialog.theme_row.current == THEME_DARK

@pytest.fixture
def appearance_for(app, settings):
    made = []

    def make(system="light"):
        scheme = {"value": system}
        controller = Appearance(settings, app, system_scheme=lambda: scheme["value"])
        made.append(controller)
        return controller, scheme

    yield make
    for controller in made:
        controller.deleteLater()
    app.styleHints().unsetColorScheme()

def test_an_explicit_dark_choice_wins_over_the_system(appearance_for, settings):
    controller, scheme = appearance_for("light")
    settings.set_theme(THEME_DARK)
    assert theme.current() == "dark"
    assert controller.resolved() == "dark"

def test_an_explicit_light_choice_wins_over_a_dark_system(appearance_for, settings):
    controller, scheme = appearance_for("dark")
    settings.set_theme(THEME_LIGHT)
    assert theme.current() == "light"
    assert controller.resolved() == "light"

def test_the_system_choice_follows_the_system_scheme(appearance_for, settings):
    controller, scheme = appearance_for("dark")
    assert settings.theme == THEME_SYSTEM
    assert theme.current() == "dark"
    scheme["value"] = "light"
    controller.refresh()
    assert theme.current() == "light"

def test_a_system_change_notification_updates_only_in_system_mode(app, appearance_for, settings):
    controller, scheme = appearance_for("light")
    scheme["value"] = "dark"
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert theme.current() == "dark"
    settings.set_theme(THEME_LIGHT)
    scheme["value"] = "dark"
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
    assert theme.current() == "light"

def test_switching_back_to_system_picks_up_the_current_scheme(appearance_for, settings):
    controller, scheme = appearance_for("dark")
    settings.set_theme(THEME_LIGHT)
    assert theme.current() == "light"
    settings.set_theme(THEME_SYSTEM)
    assert theme.current() == "dark"

def test_other_settings_do_not_touch_the_theme(appearance_for, settings, spy_changes):
    appearance_for("light")
    before = spy_changes.count()
    settings.set_startup(STARTUP_BLANK)
    settings.set_search_engine("Bing")
    assert spy_changes.count() == before

def test_the_application_palette_is_replaced_on_every_switch(app, appearance_for, settings):
    appearance_for("light")
    assert app.palette().color(QPalette.ColorRole.Window) == QColor(theme.LIGHT["background"])
    settings.set_theme(THEME_DARK)
    assert app.palette().color(QPalette.ColorRole.Window) == QColor(theme.DARK["background"])
    settings.set_theme(THEME_LIGHT)
    assert app.palette().color(QPalette.ColorRole.Window) == QColor(theme.LIGHT["background"])

def test_an_unknown_system_scheme_counts_as_light(app):
    hints = app.styleHints()
    hints.unsetColorScheme()
    if hints.colorScheme() == Qt.ColorScheme.Dark:
        pytest.skip("o sistema desta máquina está escuro")
    assert system_scheme_name(app) == "light"

def test_refreshing_inside_a_refresh_does_not_recurse(app, settings):
    calls = []

    def scheme():
        calls.append(1)
        app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)
        return "dark"

    controller = Appearance(settings, app, system_scheme=scheme)
    assert theme.current() == "dark"
    assert len(calls) == 1
    controller.deleteLater()
    app.styleHints().unsetColorScheme()

@pytest.fixture
def button(app):
    widget = QPushButton()
    yield widget
    widget.deleteLater()

def test_a_bound_button_gets_the_icon_color_and_follows_the_theme(button):
    icons.bind(button, "close", 20)
    assert same(dominant(button.icon().pixmap(20, 20)), theme.LIGHT["icon"])
    theme.apply("dark")
    assert same(dominant(button.icon().pixmap(20, 20)), theme.DARK["icon"])
    theme.apply("light")
    assert same(dominant(button.icon().pixmap(20, 20)), theme.LIGHT["icon"])

def test_a_palette_key_color_is_resolved_at_every_switch(button):
    icons.bind(button, "star_filled", 18, "accent")
    assert same(dominant(button.icon().pixmap(18, 18)), theme.LIGHT["accent"])
    theme.apply("dark")
    assert same(dominant(button.icon().pixmap(18, 18)), theme.DARK["accent"])

def test_a_literal_color_never_changes(button):
    icons.bind(button, "close", 16, "#FFFFFF")
    theme.apply("dark")
    assert same(dominant(button.icon().pixmap(16, 16)), "#FFFFFF")

def test_rebinding_replaces_the_previous_icon(button):
    icons.bind(button, "close", 20)
    icons.bind(button, "close", 20, "#FFFFFF")
    theme.apply("dark")
    assert same(dominant(button.icon().pixmap(20, 20)), "#FFFFFF")
    icons.bind(button, "close", 20)
    assert same(dominant(button.icon().pixmap(20, 20)), theme.DARK["icon"])

def test_the_disabled_icon_follows_the_theme(button):
    icons.bind(button, "close", 20)
    theme.apply("dark")
    disabled = button.icon().pixmap(20, 20, mode=QIcon.Mode.Disabled)
    assert same(dominant(disabled), theme.DARK["icon_disabled"])

def test_a_bound_label_follows_the_theme(app):
    label = QLabel()
    icons.bind_label(label, "lock", "secure", 16)
    assert same(dominant(label.pixmap()), theme.LIGHT["secure"])
    theme.apply("dark")
    assert same(dominant(label.pixmap()), theme.DARK["secure"])
    label.deleteLater()

def test_an_unbound_label_is_left_alone(app):
    label = QLabel()
    icons.bind_label(label, "lock", "secure", 16)
    icons.unbind_label(label)
    label.setText("texto")
    theme.apply("dark")
    assert label.pixmap().isNull()
    assert label.text() == "texto"
    icons.unbind_label(label)
    label.deleteLater()

def test_destroyed_widgets_do_not_break_a_theme_switch(app):
    doomed = QPushButton()
    label = QLabel()
    icons.bind(doomed, "close", 20)
    icons.bind_label(label, "lock", "secure", 16)
    doomed.deleteLater()
    label.deleteLater()
    QTest.qWait(30)
    gc.collect()
    theme.apply("dark")
    theme.apply("light")

def test_pixmaps_are_cached_per_color_and_size():
    first = icons.pixmap("close", "#112233", 14)
    assert icons.pixmap("close", "#112233", 14) is first
    assert icons.pixmap("close", "#112234", 14) is not first
    assert icons.pixmap("close", "#112233", 16) is not first

@BOTH
def test_the_error_pages_use_the_active_palette(name):
    theme.apply(name)
    colors = palette_of(name)
    other = theme.DARK if name == "light" else theme.LIGHT
    for html in (
        error_pages.render_network_error("https://exemplo.test", "net::ERR_NAME_NOT_RESOLVED"),
        error_pages.render_certificate_error("https://exemplo.test", "net::ERR_CERT_DATE_INVALID"),
    ):
        assert colors["gradient_top"] in html and colors["gradient_bottom"] in html
        assert colors["surface"] in html and colors["border"] in html
        assert colors["text"] in html and colors["text_secondary"] in html
        assert other["gradient_bottom"] not in html and other["text"] not in html

def test_the_certificate_title_uses_the_themed_error_color():
    theme.apply("dark")
    html = error_pages.render_certificate_error("https://exemplo.test", "net::ERR_CERT_DATE_INVALID")
    assert f".cert h1{{color:{theme.DARK['error']}}}" in html

def test_the_dark_error_page_shadow_is_stronger_than_the_light_one():
    light = error_pages.render_network_error("https://exemplo.test", "net::ERR_NAME_NOT_RESOLVED")
    theme.apply("dark")
    dark = error_pages.render_network_error("https://exemplo.test", "net::ERR_NAME_NOT_RESOLVED")
    assert "rgba(25,35,45,0.08)" in light
    assert "rgba(0,0,0,0.45)" in dark

class FakeHints:
    def __init__(self):
        self.calls = []
        self.colorSchemeChanged = FakeSignal()

    def unsetColorScheme(self):
        self.calls.append("unset")

    def setColorScheme(self, scheme):
        self.calls.append(scheme)

    def colorScheme(self):
        return Qt.ColorScheme.Unknown

class FakeSignal:
    def connect(self, slot):
        self.slot = slot

class FakeApp:
    def __init__(self):
        self.hints = FakeHints()
        self.palettes = []

    def styleHints(self):
        return self.hints

    def setPalette(self, palette):
        self.palettes.append(palette)

def test_the_requested_qt_color_scheme_matches_each_mode(settings):
    fake = FakeApp()
    controller = Appearance(settings, fake, system_scheme=lambda: "light")
    assert fake.hints.calls == ["unset"]
    settings.set_theme(THEME_DARK)
    settings.set_theme(THEME_LIGHT)
    settings.set_theme(THEME_SYSTEM)
    assert fake.hints.calls == ["unset", Qt.ColorScheme.Dark, Qt.ColorScheme.Light, "unset"]
    assert len(fake.palettes) == 4
    controller.deleteLater()

def test_a_system_notification_is_ignored_when_the_choice_is_explicit(app, settings, monkeypatch):
    controller = Appearance(settings, app, system_scheme=lambda: "light")
    settings.set_theme(THEME_DARK)
    calls = []
    monkeypatch.setattr(controller, "refresh", lambda: calls.append(1))
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert calls == []
    settings.set_theme(THEME_SYSTEM)
    calls.clear()
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert calls == [1]
    controller.deleteLater()
    app.styleHints().unsetColorScheme()
