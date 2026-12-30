import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QWidget
from guild.ui import theme
from guild.ui.glass import GlassFrame
from guild.ui.main_window import MainWindow
from tests.helpers import show_and_settle

BACKDROP = QColor("#FF00FF")
SIZE = (220, 110)
THEMES = pytest.mark.parametrize("mode", ["light", "dark"])
MODES = pytest.mark.parametrize("effects", [True, False], ids=["effects", "flat"])

def configure(monkeypatch, effects):
    if effects:
        monkeypatch.delenv("GUILD_NO_EFFECTS", raising=False)
    else:
        monkeypatch.setenv("GUILD_NO_EFFECTS", "1")

def render(frame) -> QImage:
    frame.resize(*SIZE)
    image = QImage(frame.size(), QImage.Format.Format_ARGB32)
    image.fill(BACKDROP)
    frame.render(image, renderFlags=QWidget.RenderFlag.DrawChildren)
    return image

def close(color: QColor, expected, tolerance: int = 2) -> bool:
    target = QColor(expected)
    return all(
        abs(a - b) <= tolerance
        for a, b in ((color.red(), target.red()), (color.green(), target.green()), (color.blue(), target.blue()))
    )

def center(image: QImage) -> QColor:
    return image.pixelColor(image.width() // 2, image.height() // 2)

@THEMES
@MODES
def test_a_solid_panel_hides_everything_behind_it(app, monkeypatch, mode, effects):
    configure(monkeypatch, effects)
    theme.apply(mode)
    frame = GlassFrame(solid=True)
    image = render(frame)
    assert center(image).alpha() == 255
    assert close(center(image), theme.PALETTE["surface"], 1)
    frame.deleteLater()

@THEMES
@MODES
def test_a_solid_panel_is_the_same_color_across_its_whole_height(app, monkeypatch, mode, effects):
    configure(monkeypatch, effects)
    theme.apply(mode)
    frame = GlassFrame(solid=True)
    image = render(frame)
    pad = frame._pad
    x = image.width() // 2
    top, bottom = pad + 4, image.height() - pad - frame._shadow_dy - 5
    colors = [image.pixelColor(x, y) for y in range(top, bottom)]
    assert all(close(color, theme.PALETTE["surface"], 1) for color in colors)
    frame.deleteLater()

@THEMES
def test_a_solid_panel_has_no_reflection_line_on_top(app, monkeypatch, mode):
    configure(monkeypatch, True)
    theme.apply(mode)
    frame = GlassFrame(solid=True)
    image = render(frame)
    pad = frame._pad
    x = image.width() // 2
    for y in range(pad + 1, pad + 4):
        assert close(image.pixelColor(x, y), theme.PALETTE["surface"], 1)
    frame.deleteLater()

@THEMES
def test_a_solid_panel_has_a_thin_edge_and_a_soft_shadow(app, monkeypatch, mode):
    configure(monkeypatch, True)
    theme.apply(mode)
    frame = GlassFrame(solid=True)
    image = render(frame)
    pad = frame._pad
    middle = image.height() // 2
    assert close(image.pixelColor(pad, middle), theme.PALETTE["border_strong"], 3)
    shadow = image.pixelColor(pad - 2, middle)
    assert shadow != BACKDROP
    assert image.pixelColor(0, middle) == BACKDROP
    frame.deleteLater()

@MODES
def test_the_fill_of_solid_panels_follows_the_theme(app, monkeypatch, effects):
    configure(monkeypatch, effects)
    frame = GlassFrame(solid=True)
    theme.apply("light")
    light = render(frame)
    theme.apply("dark")
    dark = render(frame)
    assert center(light) != center(dark)
    assert close(center(dark), theme.DARK["surface"], 1)
    assert close(center(light), theme.LIGHT["surface"], 1)
    frame.deleteLater()

def test_the_default_frame_is_still_glass_in_the_light_theme(app, monkeypatch):
    configure(monkeypatch, True)
    theme.apply("light")
    frame = GlassFrame()
    image = render(frame)
    assert center(image).green() < 245
    frame.deleteLater()

def test_a_frame_is_glass_unless_it_asks_to_be_solid(app):
    assert GlassFrame()._solid is False
    assert GlassFrame(solid=True)._solid is True

@pytest.fixture
def window(app, monkeypatch):
    monkeypatch.delenv("GUILD_NO_EFFECTS", raising=False)
    win = MainWindow()
    show_and_settle(win)
    yield win
    win.close()

@pytest.mark.parametrize(
    "name",
    ["history_panel", "bookmarks_panel", "logins_panel", "settings_dialog", "clear_dialog", "print_dialog", "find_bar", "suggestions", "permission_popover", "download_toast"],
)
def test_every_panel_over_the_page_is_solid(window, name):
    assert getattr(window, name)._solid is True

def test_the_main_bar_keeps_its_glass(window):
    assert window.top_bar._solid is False

@THEMES
@pytest.mark.parametrize(
    "name",
    ["history_panel", "bookmarks_panel", "logins_panel", "settings_dialog", "clear_dialog", "print_dialog", "find_bar", "suggestions", "permission_popover", "download_toast"],
)
def test_the_real_panels_hide_the_page_behind_them(window, monkeypatch, mode, name):
    theme.apply(mode)
    panel = getattr(window, name)
    image = render(panel)
    color = image.pixelColor(panel._pad + 3, image.height() // 2)
    assert color.alpha() == 255
    assert close(color, theme.PALETTE["surface"], 1)

def test_the_panels_stay_solid_without_effects_too(app, monkeypatch):
    configure(monkeypatch, False)
    win = MainWindow()
    show_and_settle(win)
    for name in ("history_panel", "settings_dialog", "clear_dialog"):
        panel = getattr(win, name)
        image = render(panel)
        assert close(image.pixelColor(panel._pad + 3, image.height() // 2), theme.PALETTE["surface"], 1)
    win.close()
