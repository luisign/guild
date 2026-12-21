import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QPoint, QPointF, QRect, QSize, QUrl
from PySide6.QtGui import QColor, QEnterEvent, QImage, QPainter, QPalette, QStandardItem, QStandardItemModel
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QStyleOptionViewItem
from guild.core.page_manager import PageManager
from guild.core.settings import THEME_DARK, THEME_LIGHT, Settings
from guild.core.storage import Storage
from guild.ui import theme
from guild.ui.browser_page import BrowserPage
from guild.ui.glass import GlassFrame
from guild.ui.list_panel import META_ROLE, SUBTITLE_ROLE, _RowDelegate
from guild.ui.main_window import MainWindow
from guild.ui.map_view import CARD_H, MapView
from guild.ui.window_chrome import HOVER_ICON_COLOR, CloseButton, RoundedBody
from guild.ui.window_manager import WindowManager
from guild.utils.constants import BLANK_URL
from tests.helpers import make_page, show_and_settle, wait_until

EFFECTS = pytest.mark.parametrize("effects", [True, False], ids=["effects", "flat"])

def lightness(color: QColor) -> int:
    return QColor(color.red(), color.green(), color.blue()).lightness()

def center_pixel(widget) -> QColor:
    image = widget.grab().toImage()
    return image.pixelColor(image.width() // 2, image.height() // 2)

def icon_color(button, size: int = 20) -> QColor:
    image = button.icon().pixmap(QSize(size, size)).toImage()
    best = QColor()
    best_alpha = -1
    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            if color.alpha() > best_alpha:
                best_alpha = color.alpha()
                best = color
    return best

def near(color: QColor, expected: str, tolerance: int = 12) -> bool:
    target = QColor(expected)
    return all(
        abs(a - b) <= tolerance
        for a, b in ((color.red(), target.red()), (color.green(), target.green()), (color.blue(), target.blue()))
    )

@pytest.fixture
def make_env(monkeypatch):
    def configure(effects):
        if not effects:
            monkeypatch.setenv("GUILD_NO_EFFECTS", "1")

    return configure

@EFFECTS
def test_the_glass_panel_is_light_in_the_light_theme_and_dark_in_the_dark_one(app, make_env, effects):
    make_env(effects)
    frame = GlassFrame()
    frame.resize(160, 80)
    assert lightness(center_pixel(frame)) > 235
    theme.apply("dark")
    assert lightness(center_pixel(frame)) < 70
    theme.apply("light")
    assert lightness(center_pixel(frame)) > 235
    frame.deleteLater()

def test_the_flat_panel_uses_the_surface_color(app, make_env):
    make_env(False)
    frame = GlassFrame()
    frame.resize(160, 80)
    theme.apply("dark")
    assert near(center_pixel(frame), theme.DARK["surface"], 2)
    frame.deleteLater()

def test_the_glass_edge_and_shadow_follow_the_theme(app, make_env):
    make_env(True)
    frame = GlassFrame()
    frame.resize(160, 80)
    frame.show()
    light = frame.grab().toImage().pixelColor(2, frame.height() // 2)
    theme.apply("dark")
    dark = frame.grab().toImage().pixelColor(2, frame.height() // 2)
    assert dark.alpha() > light.alpha() or lightness(dark) != lightness(light)
    frame.deleteLater()

@pytest.fixture(params=[True, False], ids=["effects", "flat"])
def map_setup(app, request, monkeypatch):
    if not request.param:
        monkeypatch.setenv("GUILD_NO_EFFECTS", "1")
    manager = PageManager()
    view = MapView(manager)
    view.resize(900, 600)
    root = manager.open_page("about:blank", load=False)
    child = manager.open_page("about:blank", parent_id=root, load=False)
    view.show()
    QTest.qWait(100)
    view.open()
    yield manager, view, root, child
    view.close()
    manager.stack.close()

def card_pixel(view, node_id) -> QColor:
    point = view.mapFromScene(view.item_for(node_id).pos()) + QPoint(0, int(CARD_H / 2) - 6)
    return view.viewport().grab().toImage().pixelColor(point)

def corner_pixel(view) -> QColor:
    return view.viewport().grab().toImage().pixelColor(4, 4)

def test_map_cards_are_light_in_the_light_theme(map_setup):
    manager, view, root, child = map_setup
    assert lightness(card_pixel(view, root)) > 225

def test_map_cards_turn_dark_when_the_theme_changes(map_setup):
    manager, view, root, child = map_setup
    card_pixel(view, root)
    theme.apply("dark")
    QTest.qWait(50)
    assert lightness(card_pixel(view, root)) < 80
    assert lightness(card_pixel(view, child)) < 80
    theme.apply("light")
    QTest.qWait(50)
    assert lightness(card_pixel(view, root)) > 225

def test_a_map_opened_in_the_dark_theme_is_dark_from_the_start(app, monkeypatch):
    theme.apply("dark")
    manager = PageManager()
    view = MapView(manager)
    view.resize(900, 600)
    root = manager.open_page("about:blank", load=False)
    view.show()
    QTest.qWait(100)
    view.open()
    assert lightness(card_pixel(view, root)) < 80
    view.close()
    manager.stack.close()

def test_the_map_draws_the_active_card_border_with_the_themed_accent(map_setup):
    manager, view, root, child = map_setup
    item = view.item_for(manager.graph.active_id)
    edge = view.mapFromScene(item.pos()) + QPoint(0, -int(CARD_H / 2) + 1)
    assert lightness(view.viewport().grab().toImage().pixelColor(edge)) < 100
    theme.apply("dark")
    QTest.qWait(50)
    assert lightness(view.viewport().grab().toImage().pixelColor(edge)) > 150

@pytest.fixture
def delegate_image():
    def paint(hovered, selected=False):
        model = QStandardItemModel()
        item = QStandardItem("Título")
        item.setData("https://exemplo.test", SUBTITLE_ROLE)
        item.setData("10:00", META_ROLE)
        model.appendRow(item)
        delegate = _RowDelegate()
        delegate.hovered_row = 0 if hovered else -1
        option = QStyleOptionViewItem()
        option.rect = QRect(0, 0, 320, 56)
        if selected:
            option.state |= option.state.__class__.State_Selected
        base = QColor(theme.PALETTE["surface"])
        image = QImage(320, 56, QImage.Format.Format_ARGB32)
        image.fill(base)
        painter = QPainter(image)
        delegate.paint(painter, option, model.index(0, 0))
        painter.end()
        return image, base

    return paint

def test_a_hovered_row_darkens_the_light_panel(app, delegate_image):
    image, base = delegate_image(True)
    assert lightness(image.pixelColor(10, 28)) < lightness(base)

def test_a_hovered_row_lightens_the_dark_panel(app, delegate_image):
    theme.apply("dark")
    image, base = delegate_image(True)
    assert lightness(image.pixelColor(10, 28)) > lightness(base)

def test_a_row_without_hover_is_left_untouched(app, delegate_image):
    image, base = delegate_image(False)
    assert image.pixelColor(10, 28) == base
    theme.apply("dark")
    image, base = delegate_image(False)
    assert image.pixelColor(10, 28) == base

def test_the_selected_row_is_stronger_than_the_hovered_one(app, delegate_image):
    hovered, base = delegate_image(True)
    selected, _ = delegate_image(False, selected=True)
    assert abs(lightness(selected.pixelColor(10, 28)) - lightness(base)) > abs(
        lightness(hovered.pixelColor(10, 28)) - lightness(base)
    )

def test_the_row_text_follows_the_theme(app, delegate_image):
    def text_extremes(image):
        values = [lightness(image.pixelColor(x, y)) for x in range(30, 120) for y in range(8, 26)]
        return min(values), max(values)

    light, base = delegate_image(False)
    assert text_extremes(light)[0] < 120
    theme.apply("dark")
    dark, base = delegate_image(False)
    assert text_extremes(dark)[1] > 150

@EFFECTS
def test_the_window_body_paints_the_themed_background(app, make_env, effects):
    make_env(effects)
    body = RoundedBody()
    body.resize(200, 120)
    assert lightness(center_pixel(body)) > 235
    theme.apply("dark")
    assert lightness(center_pixel(body)) < 70
    body.deleteLater()

def test_the_rounded_window_body_border_follows_the_theme(app):
    body = RoundedBody()
    body.resize(200, 120)
    body.set_radius(16)
    light = body.grab().toImage().pixelColor(100, 0)
    theme.apply("dark")
    dark = body.grab().toImage().pixelColor(100, 0)
    assert near(dark, theme.DARK["border"], 12)
    assert near(light, theme.LIGHT["border"], 12)
    body.deleteLater()

def test_the_close_button_turns_white_on_hover_and_back(app):
    button = CloseButton()
    assert near(icon_color(button), theme.LIGHT["icon"])
    enter = QEnterEvent(QPointF(1, 1), QPointF(1, 1), QPointF(1, 1))
    button.enterEvent(enter)
    assert near(icon_color(button), HOVER_ICON_COLOR)
    theme.apply("dark")
    assert near(icon_color(button), HOVER_ICON_COLOR)
    button.leaveEvent(enter)
    assert near(icon_color(button), theme.DARK["icon"])
    button.deleteLater()

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    yield win
    win.close()
    win.deleteLater()
    QTest.qWait(50)

def test_the_main_window_restyles_itself_when_the_theme_changes(window):
    light = window.styleSheet()
    assert light == theme.stylesheet()
    theme.apply("dark")
    assert window.styleSheet() == theme.stylesheet()
    assert window.styleSheet() != light
    assert theme.DARK["text"] in window.styleSheet()
    theme.apply("light")
    assert window.styleSheet() == light

def test_the_address_placeholder_follows_the_theme(window):
    def placeholder():
        return window.address.palette().color(QPalette.ColorRole.PlaceholderText)

    assert lightness(placeholder()) < 120
    theme.apply("dark")
    assert lightness(placeholder()) > 150
    theme.apply("light")
    assert lightness(placeholder()) < 120

def test_the_toolbar_icons_follow_the_theme(window):
    for button in (window.back_button, window.forward_button, window.reload_button, window.map_button, window.menu_button):
        theme.apply("light")
        assert near(icon_color(button), theme.LIGHT["icon"]), button.toolTip()
        theme.apply("dark")
        assert near(icon_color(button), theme.DARK["icon"]), button.toolTip()

def test_the_filled_star_is_drawn_in_the_accent_color_of_each_theme(app, tmp_path):
    storage = Storage(":memory:")
    win = MainWindow(storage=storage)
    show_and_settle(win)
    win.navigate(make_page(tmp_path, "a.html", "Pagina A"))
    assert wait_until(lambda: win.page.title() == "Pagina A")
    assert wait_until(lambda: win.star_button.isEnabled())
    assert near(icon_color(win.star_button, 18), theme.LIGHT["icon"])
    win.star_button.click()
    assert win.current_page_bookmarked
    assert near(icon_color(win.star_button, 18), theme.LIGHT["accent"])
    theme.apply("dark")
    assert near(icon_color(win.star_button, 18), theme.DARK["accent"])
    win.star_button.click()
    assert not win.current_page_bookmarked
    assert near(icon_color(win.star_button, 18), theme.DARK["icon"])
    win.close()
    win.deleteLater()
    storage.close()
    QTest.qWait(50)

def opaque_colors(label):
    image = label.pixmap().toImage()
    colors = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
    return [color for color in colors if color.alpha() > 240]

def test_the_private_badge_follows_the_theme(app):
    win = MainWindow(private=True)
    show_and_settle(win)
    light = opaque_colors(win.private_badge)
    assert light and all(near(color, theme.LIGHT["text"]) for color in light)
    theme.apply("dark")
    dark = opaque_colors(win.private_badge)
    assert dark and all(near(color, theme.DARK["text"]) for color in dark)
    win.close()
    win.deleteLater()
    QTest.qWait(50)

def test_the_security_lock_follows_the_theme(app, monkeypatch):
    win = MainWindow()
    show_and_settle(win)
    monkeypatch.setattr(win.view, "url", lambda: QUrl("https://exemplo.test/"))
    win._update_security()
    assert win.security_label.isVisibleTo(win)
    light = opaque_colors(win.security_label)
    assert light and all(near(color, theme.LIGHT["secure"]) for color in light)
    theme.apply("dark")
    dark = opaque_colors(win.security_label)
    assert dark and all(near(color, theme.DARK["secure"]) for color in dark)
    win.close()
    win.deleteLater()
    QTest.qWait(50)

def test_a_text_badge_is_not_overwritten_by_a_theme_switch(app, monkeypatch):
    win = MainWindow()
    show_and_settle(win)
    monkeypatch.setattr(win.view, "url", lambda: QUrl("https://exemplo.test/"))
    win._update_security()
    monkeypatch.setattr(win.view, "url", lambda: QUrl("http://exemplo.test/"))
    win._update_security()
    text = win.security_label.text()
    assert text
    theme.apply("dark")
    assert win.security_label.text() == text
    assert win.security_label.pixmap().isNull()
    win.close()
    win.deleteLater()
    QTest.qWait(50)

def test_the_map_background_inside_the_window_follows_the_theme(window):
    window.map_button.click()
    QTest.qWait(100)
    assert lightness(corner_pixel(window.map_view)) > 225
    theme.apply("dark")
    QTest.qWait(100)
    assert lightness(corner_pixel(window.map_view)) < 80
    assert lightness(card_pixel(window.map_view, window.manager.graph.active_id)) < 80
    theme.apply("light")
    QTest.qWait(100)
    assert lightness(corner_pixel(window.map_view)) > 225

def test_the_window_grab_is_dark_overall_in_the_dark_theme(window):
    theme.apply("dark")
    QTest.qWait(100)
    image = window.grab().toImage()
    samples = [image.pixelColor(x, y) for x in range(20, image.width() - 20, 60) for y in (10, 40, 80)]
    assert sum(lightness(color) for color in samples) / len(samples) < 90

def test_the_window_manager_applies_the_stored_theme_to_every_window(app):
    store = Settings()
    store.set_theme(THEME_DARK)
    manager = WindowManager(settings=store, restore_session=False)
    first = manager.open_window()
    second = manager.open_window()
    QTest.qWait(100)
    assert theme.current() == "dark"
    assert first.styleSheet() == second.styleSheet() == theme.stylesheet()
    store.set_theme(THEME_LIGHT)
    assert theme.current() == "light"
    assert first.styleSheet() == second.styleSheet() == theme.stylesheet()
    assert theme.DARK["text"] not in first.styleSheet()
    first.close()
    second.close()
    QTest.qWait(100)
    store.deleteLater()

def test_a_window_opened_later_starts_in_the_current_theme(app):
    store = Settings()
    manager = WindowManager(settings=store, restore_session=False)
    first = manager.open_window()
    store.set_theme(THEME_DARK)
    later = manager.open_window()
    QTest.qWait(100)
    assert later.styleSheet() == theme.stylesheet()
    assert theme.DARK["background"] in theme.stylesheet(effects=False)
    first.close()
    later.close()
    QTest.qWait(100)
    store.deleteLater()

class PaintCounter:
    def __init__(self, widget_class):
        self.count = 0
        counter = self

        class Counting(widget_class):
            def paintEvent(self, event):
                counter.count += 1
                super().paintEvent(event)

        self.cls = Counting

@pytest.mark.parametrize("widget_class", [GlassFrame, RoundedBody], ids=["glass", "body"])
def test_visible_surfaces_repaint_themselves_when_the_theme_changes(app, widget_class):
    counter = PaintCounter(widget_class)
    widget = counter.cls()
    widget.resize(160, 80)
    widget.show()
    QTest.qWait(80)
    before = counter.count
    theme.apply("dark")
    QTest.qWait(80)
    assert counter.count > before
    widget.close()
    widget.deleteLater()

def test_the_dark_glass_highlight_is_subtle(app, make_env):
    make_env(True)
    theme.apply("dark")
    frame = GlassFrame()
    frame.resize(160, 80)
    top = frame.contentsMargins().top() + 1
    pixel = frame.grab().toImage().pixelColor(80, top)
    assert lightness(pixel) < 130
    frame.deleteLater()

def test_the_light_glass_highlight_stays_white(app, make_env):
    make_env(True)
    frame = GlassFrame()
    frame.resize(160, 80)
    top = frame.contentsMargins().top() + 1
    pixel = frame.grab().toImage().pixelColor(80, top)
    assert lightness(pixel) > 245
    frame.deleteLater()

def test_the_top_of_the_map_cards_follows_the_theme_too(map_setup):
    manager, view, root, child = map_setup
    point = view.mapFromScene(view.item_for(root).pos()) + QPoint(0, -int(CARD_H / 2) + 6)

    def top_pixel():
        return view.viewport().grab().toImage().pixelColor(point)

    assert lightness(top_pixel()) > 225
    theme.apply("dark")
    QTest.qWait(50)
    assert lightness(top_pixel()) < 90

@pytest.mark.parametrize("name", ["light", "dark"])
def test_the_flat_stylesheet_maps_hover_and_pressed_to_their_own_colors(name):
    theme.apply(name)
    colors = theme.PALETTE
    qss = theme.stylesheet(effects=False)
    assert f"QToolButton:hover {{ background: {colors['hover']}; }}" in qss
    assert f"QToolButton:pressed {{ background: {colors['pressed']}; }}" in qss

@pytest.fixture
def blank_page(app):
    page = BrowserPage()
    yield page
    page.deleteLater()
    QTest.qWait(30)

def test_a_blank_page_is_white_in_the_light_theme(blank_page):
    assert blank_page.backgroundColor() == QColor("white")

def test_a_blank_page_takes_the_dark_background_and_gives_it_back(blank_page):
    theme.apply("dark")
    assert blank_page.backgroundColor() == QColor(theme.DARK["background"])
    theme.apply("light")
    assert blank_page.backgroundColor() == QColor("white")

def test_a_page_opened_in_the_dark_theme_starts_dark(app):
    theme.apply("dark")
    page = BrowserPage()
    assert page.backgroundColor() == QColor(theme.DARK["background"])
    page.deleteLater()
    QTest.qWait(30)

def test_real_pages_keep_the_white_background_in_the_dark_theme(blank_page, tmp_path):
    theme.apply("dark")
    blank_page.load(QUrl(make_page(tmp_path, "a.html", "Pagina A")))
    assert wait_until(lambda: blank_page.title() == "Pagina A")
    assert blank_page.backgroundColor() == QColor("white")
    blank_page.load(QUrl(BLANK_URL))
    assert wait_until(lambda: blank_page.url().toString() == BLANK_URL)
    assert blank_page.backgroundColor() == QColor(theme.DARK["background"])
