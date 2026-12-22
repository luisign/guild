import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QWidgetAction

from guild import i18n
from guild.core.settings import SCALES
from guild.ui import scaling
from guild.ui.browser_page import BrowserPage
from guild.ui.main_window import MainWindow
from guild.ui.zoom_row import ZoomRow
from tests.helpers import make_page, run_js, show_and_settle, wait_until

CTRL = Qt.KeyboardModifier.ControlModifier
KEYPAD = Qt.KeyboardModifier.KeypadModifier
LOGGER = "<script>window.log=[];document.addEventListener('keydown',e=>log.push(e.key));</script>"

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    win.activateWindow()
    yield win
    win.close()

def press(window, key, modifiers=CTRL):
    QTest.keyClick(window.view.focusProxy() or window.view, key, modifiers)
    QTest.qWait(30)

def load(window, tmp_path, name, title, body=""):
    window.navigate(make_page(tmp_path, name, title, body))
    assert wait_until(lambda: window.page.title() == title)

def percent(window):
    return window.page.zoom_percent

def open_menu(window):
    menu = window.menu_button.menu()
    menu.popup(window.menu_button.mapToGlobal(QPoint(0, window.menu_button.height())))
    QTest.qWait(100)
    return menu

def test_a_page_starts_at_one_hundred_percent_with_no_indicator(window):
    assert percent(window) == 100
    assert window.page.zoomFactor() == 1.0
    assert not window.zoom_button.isVisible()

def test_ctrl_equals_zooms_in_step_by_step(window):
    window.view.setFocus()
    steps = []
    for _ in range(4):
        press(window, Qt.Key.Key_Equal)
        steps.append(percent(window))
    assert steps == [110, 125, 150, 175]
    assert window.page.zoomFactor() == pytest.approx(1.75)

def test_ctrl_plus_on_the_numeric_keypad_zooms_in_too(window):
    window.view.setFocus()
    press(window, Qt.Key.Key_Plus, CTRL | KEYPAD)
    assert percent(window) == 110

def test_the_ctrl_plus_shortcut_exists_next_to_ctrl_equals(window):
    assert window.shortcuts["Ctrl++"].key().toString() == "Ctrl++"
    assert window.shortcuts["Ctrl+="].key().toString() == "Ctrl+="
    window.shortcuts["Ctrl++"].activated.emit()
    assert percent(window) == 110

def test_ctrl_minus_zooms_out_and_ctrl_zero_goes_back_to_one_hundred(window):
    window.view.setFocus()
    press(window, Qt.Key.Key_Minus)
    press(window, Qt.Key.Key_Minus)
    assert percent(window) == 80
    assert window.page.zoomFactor() == pytest.approx(0.8)
    press(window, Qt.Key.Key_0)
    assert percent(window) == 100
    assert window.page.zoomFactor() == 1.0

def test_the_zoom_shortcuts_do_not_reach_the_web_page(window, tmp_path):
    load(window, tmp_path, "keys.html", "Keys", LOGGER)
    window.view.setFocus()
    for key in (Qt.Key.Key_Equal, Qt.Key.Key_Minus, Qt.Key.Key_0):
        press(window, key)
    pressed = run_js(window.page, "JSON.stringify(log)")
    assert "=" not in pressed and "-" not in pressed and "0" not in pressed

def test_the_zoom_stops_at_both_ends(window):
    for _ in range(30):
        window.zoom_in()
    assert percent(window) == 500
    assert window.page.zoomFactor() == pytest.approx(5.0)
    for _ in range(30):
        window.zoom_out()
    assert percent(window) == 25
    assert window.page.zoomFactor() == pytest.approx(0.25)

@pytest.mark.parametrize("scale", [percent / 100 for percent in SCALES])
def test_the_page_never_asks_the_engine_for_a_factor_it_refuses(app, scale):
    scaling.set_active(scale)
    win = MainWindow()
    show_and_settle(win)
    for _ in range(30):
        win.zoom_out()
    assert win.page.zoomFactor() == pytest.approx(win.page.zoom_percent / 100 / scale)
    assert win.page.zoomFactor() >= 0.25 - 1e-9
    for _ in range(30):
        win.zoom_in()
    assert win.page.zoom_percent == 500
    assert win.page.zoomFactor() == pytest.approx(5 / scale)
    win.close()

def test_the_zoom_keeps_working_with_the_interface_scale(app):
    scaling.set_active(1.5)
    win = MainWindow()
    show_and_settle(win)
    assert win.page.zoomFactor() == pytest.approx(1 / 1.5)
    win.zoom_in()
    assert win.page.zoom_percent == 110
    assert win.page.zoomFactor() == pytest.approx(1.1 / 1.5)
    win.reset_zoom()
    assert win.page.zoomFactor() == pytest.approx(1 / 1.5)
    win.close()

def test_the_zoom_really_changes_the_size_of_the_page(window, tmp_path):
    load(window, tmp_path, "size.html", "Size")
    base = run_js(window.page, "innerWidth")
    for _ in range(5):
        window.zoom_in()
    assert wait_until(lambda: run_js(window.page, "innerWidth") == pytest.approx(base / 2, abs=1))
    window.reset_zoom()
    assert wait_until(lambda: run_js(window.page, "innerWidth") == base)

def test_the_start_page_follows_the_zoom(window):
    assert window.page.url().toString() == "about:blank"
    base = run_js(window.page, "innerWidth")
    for _ in range(5):
        window.zoom_in()
    assert wait_until(lambda: run_js(window.page, "innerWidth") == pytest.approx(base / 2, abs=1))

def test_the_zoom_belongs_to_the_page_not_to_the_site(window, tmp_path):
    url = make_page(tmp_path, "site.html", "Site")
    window.navigate(url)
    assert wait_until(lambda: window.page.title() == "Site")
    window.zoom_in()
    window.zoom_in()
    first = window.manager.current_id
    window.new_page()
    window.navigate(url)
    assert wait_until(lambda: window.page.title() == "Site")
    assert window.manager.current_id != first
    assert percent(window) == 100
    window.manager.activate(first)
    assert percent(window) == 125

def test_the_zoom_stays_on_the_page_while_it_navigates(window, tmp_path):
    load(window, tmp_path, "one.html", "One")
    window.zoom_in()
    load(window, tmp_path, "two.html", "Two")
    assert percent(window) == 110
    assert window.page.zoomFactor() == pytest.approx(1.1)

def test_the_zoom_is_not_saved_anywhere(app, tmp_path):
    from guild.core.settings import Settings
    from guild.core.storage import Storage

    settings_file = tmp_path / "settings.conf"
    storage = Storage(tmp_path / "guild.db")
    win = MainWindow(settings=Settings(settings_file), storage=storage)
    show_and_settle(win)
    win.navigate(make_page(tmp_path, "site.html", "Site"))
    assert wait_until(lambda: win.page.title() == "Site")
    win.zoom_in()
    win.zoom_in()
    win.close()
    stored = settings_file.read_text(encoding="utf-8") if settings_file.exists() else ""
    assert "zoom" not in stored.lower()
    other = MainWindow(settings=Settings(settings_file), storage=storage)
    show_and_settle(other)
    other.navigate(make_page(tmp_path, "site.html", "Site"))
    assert wait_until(lambda: other.page.title() == "Site")
    assert other.page.zoom_percent == 100
    assert other.page.zoomFactor() == 1.0
    other.close()

def test_the_indicator_shows_only_when_the_zoom_is_not_one_hundred(window):
    window.zoom_in()
    window.zoom_in()
    assert window.zoom_button.isVisible()
    assert window.zoom_button.text() == "125%"
    window.zoom_out()
    assert window.zoom_button.text() == "110%"
    window.zoom_out()
    assert not window.zoom_button.isVisible()
    window.zoom_out()
    assert window.zoom_button.isVisible()
    assert window.zoom_button.text() == "90%"

def test_the_indicator_sits_inside_the_address_field_before_the_star(window):
    layout = window.address_field.layout()
    widgets = [layout.itemAt(i).widget() for i in range(layout.count())]
    assert widgets.index(window.zoom_button) == widgets.index(window.star_button) - 1
    window.zoom_in()
    field = window.address_field.rect()
    spot = window.zoom_button.mapTo(window.address_field, QPoint(0, 0))
    assert field.contains(spot)
    assert window.zoom_button.x() > window.address.x()

def test_clicking_the_indicator_goes_back_to_one_hundred(window):
    window.zoom_in()
    window.zoom_in()
    window.zoom_button.click()
    assert percent(window) == 100
    assert not window.zoom_button.isVisible()
    assert window.zoom_button.toolTip() == "Restaurar zoom para 100%"

def test_the_indicator_follows_the_active_page(window):
    first = window.manager.current_id
    window.zoom_in()
    window.zoom_in()
    window.zoom_in()
    window.new_page()
    assert not window.zoom_button.isVisible()
    window.zoom_out()
    assert window.zoom_button.text() == "90%"
    window.manager.activate(first)
    assert window.zoom_button.text() == "150%"
    window.zoom_row.set_percent(0)
    window.manager.activate(window.manager.graph.nodes()[1].id)
    assert window.zoom_button.text() == "90%"
    assert window.zoom_row.value.text() == "90%"

def test_a_zoom_change_on_a_background_page_does_not_touch_the_indicator(window):
    first = window.manager.current_id
    window.new_page()
    window.manager.page_of(first).set_zoom_percent(200)
    assert not window.zoom_button.isVisible()
    window.manager.activate(first)
    assert window.zoom_button.text() == "200%"

def test_the_menu_has_a_zoom_row_and_a_full_screen_entry_and_settings_has_none(window):
    menu = window.menu_button.menu()
    zoom_actions = [a for a in menu.actions() if isinstance(a, QWidgetAction)]
    assert len(zoom_actions) == 1
    assert zoom_actions[0].defaultWidget() is window.zoom_row
    assert zoom_actions[0].text() == "Zoom"
    assert window.settings_dialog.findChildren(ZoomRow) == []
    texts = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert texts.index("Zoom") + 1 == texts.index("Tela cheia\tF11")

def test_the_menu_row_zooms_in_and_out_and_the_menu_stays_open(window):
    menu = open_menu(window)
    row = window.zoom_row
    assert row.value.text() == "100%"
    row.in_button.click()
    row.in_button.click()
    assert percent(window) == 125
    assert row.value.text() == "125%"
    assert menu.isVisible()
    row.out_button.click()
    assert percent(window) == 110
    assert row.value.text() == "110%"
    assert menu.isVisible()
    menu.close()

def test_the_menu_row_value_button_resets_the_zoom(window):
    window.zoom_in()
    window.zoom_in()
    menu = open_menu(window)
    assert window.zoom_row.value.text() == "125%"
    window.zoom_row.value.click()
    assert percent(window) == 100
    assert window.zoom_row.value.text() == "100%"
    menu.close()

def test_the_menu_row_buttons_are_disabled_at_the_ends(window):
    for _ in range(30):
        window.zoom_in()
    assert not window.zoom_row.in_button.isEnabled()
    assert window.zoom_row.out_button.isEnabled()
    for _ in range(30):
        window.zoom_out()
    assert window.zoom_row.in_button.isEnabled()
    assert not window.zoom_row.out_button.isEnabled()
    window.reset_zoom()
    assert window.zoom_row.in_button.isEnabled() and window.zoom_row.out_button.isEnabled()

def test_the_menu_row_matches_the_interface_scale_limits(app):
    scaling.set_active(1.5)
    win = MainWindow()
    show_and_settle(win)
    for _ in range(30):
        win.zoom_out()
    assert win.zoom_row.value.text() == "50%"
    assert not win.zoom_row.out_button.isEnabled()
    win.close()

def test_the_zoom_row_is_off_and_the_shortcuts_do_nothing_in_map_mode(window):
    window.zoom_in()
    window.open_map()
    menu = open_menu(window)
    assert not window.zoom_row.isEnabled()
    menu.close()
    window.shortcuts["Ctrl+="].activated.emit()
    window.shortcuts["Ctrl+-"].activated.emit()
    window.shortcuts["Ctrl+0"].activated.emit()
    window.reset_zoom()
    assert percent(window) == 110
    window.close_map()
    menu = open_menu(window)
    assert window.zoom_row.isEnabled()
    menu.close()

def test_the_map_keys_without_ctrl_still_zoom_only_the_map(window):
    window.open_map()
    before = window.map_view.zoom
    QTest.keyClick(window.map_view, Qt.Key.Key_Equal)
    assert window.map_view.zoom > before
    assert percent(window) == 100
    window.map_view.reset_zoom()

def test_the_page_keeps_its_zoom_when_it_shows_a_network_error(window, tmp_path):
    from tests.helpers import free_port

    window.zoom_in()
    window.navigate(f"http://127.0.0.1:{free_port()}/")
    assert wait_until(lambda: window.page.displayed_error is not None)
    assert percent(window) == 110
    assert window.page.zoomFactor() == pytest.approx(1.1)

def test_private_windows_zoom_too(app):
    win = MainWindow(private=True)
    show_and_settle(win)
    win.zoom_in()
    assert win.page.zoom_percent == 110
    assert win.zoom_button.text() == "110%"
    win.close()

@pytest.mark.parametrize(
    ("code", "label", "out", "inn", "reset"),
    [
        ("pt-BR", "Zoom", "Diminuir zoom", "Aumentar zoom", "Restaurar zoom para 100%"),
        ("en", "Zoom", "Zoom out", "Zoom in", "Reset zoom to 100%"),
        ("es", "Zoom", "Reducir zoom", "Ampliar zoom", "Restablecer zoom al 100%"),
    ],
)
def test_the_zoom_texts_follow_the_language(app, code, label, out, inn, reset):
    i18n.set_language(code)
    win = MainWindow()
    show_and_settle(win)
    row = win.zoom_row
    assert row.label.text() == label
    assert row.out_button.toolTip() == out and row.out_button.accessibleName() == out
    assert row.in_button.toolTip() == inn and row.in_button.accessibleName() == inn
    assert row.value.toolTip() == reset
    assert win.zoom_button.toolTip() == reset and win.zoom_button.accessibleName() == reset
    win.close()

def test_the_page_announces_a_zoom_change_only_when_the_zoom_changes(app):
    page = BrowserPage()
    spy = QSignalSpy(page.zoom_changed)
    page.set_zoom_percent(100)
    page.reset_zoom()
    assert spy.count() == 0
    page.set_zoom_percent(150)
    page.set_zoom_percent(150)
    assert spy.count() == 1
    assert spy.at(0) == [150]
    page.reset_zoom()
    assert spy.count() == 2
    assert spy.at(1) == [100]
    page.deleteLater()

def test_the_manager_tells_which_page_changed_its_zoom(window):
    first = window.manager.current_id
    window.new_page()
    second = window.manager.current_id
    spy = QSignalSpy(window.manager.zoom_changed)
    window.manager.page_of(first).set_zoom_percent(200)
    window.zoom_in()
    assert [spy.at(i) for i in range(spy.count())] == [[first, 200], [second, 110]]
