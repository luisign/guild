import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtTest import QTest
import guild.ui.main_window as main_window
from guild.ui import icons
from guild.ui.glass import GlassFrame
from guild.ui.main_window import MainWindow
from tests.helpers import show_and_settle

@pytest.mark.parametrize("name", icons.NAMES)
def test_every_icon_renders_something(app, name):
    pixmap = icons.pixmap(name, "#292929", 20)
    assert not pixmap.isNull()
    image = pixmap.toImage()
    painted = sum(
        1 for x in range(image.width()) for y in range(image.height()) if image.pixelColor(x, y).alpha() > 0
    )
    assert painted > 20, f"o ícone {name} saiu vazio"

def test_icon_has_distinct_disabled_variant(app):
    from PySide6.QtGui import QIcon

    ic = icons.icon("back")
    normal = ic.pixmap(20, QIcon.Mode.Normal, QIcon.State.Off).toImage()
    disabled = ic.pixmap(20, QIcon.Mode.Disabled, QIcon.State.Off).toImage()
    assert normal != disabled

def test_glass_frame_flat_mode_without_effects(app, monkeypatch):
    monkeypatch.setenv("GUILD_NO_EFFECTS", "1")
    frame = GlassFrame()
    assert frame._effects is False
    frame.resize(200, 60)
    assert not frame.grab().isNull()

def test_glass_frame_with_effects_reserves_room_for_shadow(app, monkeypatch):
    monkeypatch.delenv("GUILD_NO_EFFECTS", raising=False)
    frame = GlassFrame()
    margins = frame.contentsMargins()
    assert margins.left() > 1 and margins.bottom() > margins.top()
    frame.resize(200, 60)
    assert not frame.grab().isNull()

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    yield win
    win.close()

def test_menu_lists_documented_items_with_shortcuts(window):
    texts = [a.text() for a in window.menu_button.menu().actions() if not a.isSeparator()]
    assert texts == [
        "Histórico\tCtrl+H",
        "Favoritos\tCtrl+Shift+O",
        "Localizar na página\tCtrl+F",
        "Imprimir\tCtrl+P",
        "Ferramentas de desenvolvedor\tF12",
        "Ver código-fonte\tCtrl+U",
        "Zoom",
        "Tela cheia\tF11",
        "Nova janela\tCtrl+N",
        "Nova janela privada\tCtrl+Shift+N",
        "Limpar dados de navegação\tCtrl+Shift+Delete",
        "Configurações\tCtrl+,",
    ]

def test_only_the_implemented_entries_are_active_in_the_menu(window):
    enabled = [a.text().split("\t")[0] for a in window.menu_button.menu().actions() if a.isEnabled() and not a.isSeparator()]
    assert enabled == [
        "Histórico",
        "Favoritos",
        "Localizar na página",
        "Imprimir",
        "Ferramentas de desenvolvedor",
        "Ver código-fonte",
        "Zoom",
        "Tela cheia",
        "Nova janela",
        "Nova janela privada",
        "Limpar dados de navegação",
        "Configurações",
    ]

def test_menu_find_opens_the_find_bar(window):
    find_action = next(a for a in window.menu_button.menu().actions() if a.text().startswith("Localizar"))
    find_action.trigger()
    assert window.find_bar.isVisible()

def test_bar_has_map_and_star_buttons_without_function(window):
    assert window.map_button.text() == ""
    assert not window.map_button.icon().isNull()
    assert window.map_button.accessibleName() == "Mapa de navegação"
    assert window.star_button.toolTip()
    window.map_button.click()
    window.star_button.click()

def test_address_field_highlights_when_focused(window):
    window.focus_address_bar()
    assert window.address_field.property("focused") is True
    window.view.setFocus()
    assert window.address_field.property("focused") is False

def test_secure_state_shows_only_the_lock(window, monkeypatch):
    monkeypatch.setattr(main_window, "security_state", lambda *a, **k: main_window.SECURE)
    window._update_security()
    assert window.security_label.isVisible()
    assert window.security_label.text() == ""
    assert not window.security_label.pixmap().isNull()
    assert window.security_label.property("state") == "secure"

def test_reload_button_switches_to_stop_while_loading(window, tmp_path):
    from tests.helpers import make_page, wait_until

    window.navigate(make_page(tmp_path, "a.html", "A"))
    assert wait_until(lambda: window.page.title() == "A")
    assert wait_until(lambda: window.reload_button.property("mode") == "reload")
    window._on_load_started()
    assert window.reload_button.property("mode") == "stop"
    window._on_load_finished(True)
    assert window.reload_button.property("mode") == "reload"

def test_window_works_in_no_effects_mode(app, monkeypatch, tmp_path):
    from tests.helpers import make_page, wait_until

    monkeypatch.setenv("GUILD_NO_EFFECTS", "1")
    win = MainWindow()
    show_and_settle(win)
    try:
        assert "qlineargradient" not in win.styleSheet()
        win.navigate(make_page(tmp_path, "a.html", "Sem efeitos"))
        assert wait_until(lambda: win.page.title() == "Sem efeitos")
        win.open_find_bar()
        assert win.find_bar.isVisible()
        assert not win.grab().isNull()
    finally:
        win.close()
