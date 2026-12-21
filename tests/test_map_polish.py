import pytest
pytest.importorskip("PySide6.QtWebEngineWidgets")
import math
from PySide6.QtCore import QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtTest import QSignalSpy, QTest
from guild.core.page_manager import PageManager
from guild.ui import icons, theme
from guild.ui.map_button import MapButton
from guild.ui.main_window import MainWindow
from guild.ui.map_view import MapView
from guild.i18n import tr
from tests.helpers import serve_directory, show_and_settle, wait_until

def build(app, monkeypatch=None, effects=True):
    if monkeypatch is not None:
        monkeypatch.setattr(theme, "effects_enabled", lambda: effects)
    manager = PageManager()
    view = MapView(manager)
    view.resize(900, 600)
    root = manager.open_page("about:blank", load=False)
    manager.graph.update(root, title="Início", url="https://www.exemplo.com/")
    child = manager.open_page("about:blank", parent_id=root, load=False)
    manager.graph.update(child, title="Documentação", url="https://docs.exemplo.org/x")
    view.show()
    QTest.qWait(100)
    view.open()
    return manager, view

@pytest.fixture
def setup(app, monkeypatch):
    manager, view = build(app, monkeypatch, effects=True)
    yield manager, view
    view.close()
    manager.stack.close()

@pytest.fixture
def flat_setup(app, monkeypatch):
    manager, view = build(app, monkeypatch, effects=False)
    yield manager, view
    view.close()
    manager.stack.close()

def ids(manager):
    return [n.id for n in manager.graph.nodes()]

def solid_icon(color: str) -> QIcon:
    pixmap = QPixmap(32, 32)
    pixmap.fill(QColor(color))
    return QIcon(pixmap)

def scene_point(view, item, local) -> QPoint:
    return view.mapFromScene(item.mapToScene(local))

def color_at(view, point: QPoint) -> QColor:
    return view.grab().toImage().pixelColor(point)

def test_favicon_replaces_the_initial_letter(setup):
    manager, view = setup
    root, child = ids(manager)
    assert view.item_for(child).icon_pixmap is None
    manager._on_icon_changed(child, solid_icon("#FF0000"))
    item = view.item_for(child)
    assert item.icon_pixmap is not None
    color = color_at(view, scene_point(view, item, item.icon_rect().center()))
    assert color.red() > 200 and color.green() < 60 and color.blue() < 60
    other = view.item_for(root)
    other_color = color_at(view, scene_point(view, other, other.icon_rect().center()))
    assert other_color.green() > 100

def test_favicon_follows_the_page_icon_and_can_be_removed(setup):
    manager, view = setup
    child = ids(manager)[1]
    item = view.item_for(child)
    manager._on_icon_changed(child, solid_icon("#00AA00"))
    first = item.icon_pixmap
    assert first is not None
    manager._on_icon_changed(child, solid_icon("#0000FF"))
    point = scene_point(view, item, item.icon_rect().center())
    assert color_at(view, point).blue() > 200
    manager._on_icon_changed(child, QIcon())
    assert item.icon_pixmap is None

def test_favicon_is_kept_when_the_map_reopens(setup):
    manager, view = setup
    child = ids(manager)[1]
    manager._on_icon_changed(child, solid_icon("#FF0000"))
    view.hide()
    view.show()
    view.open()
    assert view.item_for(child).icon_pixmap is not None

def write_png(path) -> None:
    image = QImage(16, 16, QImage.Format.Format_ARGB32)
    image.fill(QColor("#C21807"))
    image.save(str(path), "PNG")

@pytest.fixture
def window(app):
    win = MainWindow()
    show_and_settle(win)
    win.activateWindow()
    yield win
    win.close()

def test_real_page_favicon_reaches_the_node(window, tmp_path):
    write_png(tmp_path / "fav.png")
    (tmp_path / "index.html").write_text(
        '<!doctype html><title>Com ícone</title><link rel="icon" type="image/png" href="/fav.png"><h1>x</h1>',
        encoding="utf-8",
    )
    server, port = serve_directory(tmp_path)
    try:
        node = window.manager.current_id
        window.navigate(f"http://127.0.0.1:{port}/index.html")
        assert wait_until(lambda: not window.manager.icon_of(node).isNull())
        window.open_map()
        item = window.map_view.item_for(node)
        assert item.icon_pixmap is not None
        color = color_at(window.map_view, scene_point(window.map_view, item, item.icon_rect().center()))
        assert color.red() > 150 and color.green() < 80
    finally:
        server.shutdown()

def test_loading_node_shows_a_spinner_only_while_loading(setup):
    manager, view = setup
    root, child = ids(manager)
    item = view.item_for(child)
    assert not item.loading and not item.spinner.isVisible()
    assert not view._spin_timer.isActive()

    manager._on_load_started(child)
    assert item.loading and item.spinner.isVisible()
    assert not view.item_for(root).spinner.isVisible()
    assert view._spin_timer.isActive()

    manager._on_load_finished(child, True)
    assert not item.loading and not item.spinner.isVisible()
    assert not view._spin_timer.isActive()

def test_spinner_turns_while_loading(setup):
    manager, view = setup
    child = ids(manager)[1]
    manager._on_load_started(child)
    item = view.item_for(child)
    start = item.spinner.angle
    QTest.qWait(300)
    assert item.spinner.angle != start

def test_spinner_timer_stops_when_the_map_is_hidden(setup):
    manager, view = setup
    child = ids(manager)[1]
    manager._on_load_started(child)
    assert view._spin_timer.isActive()
    view.hide()
    assert not view._spin_timer.isActive()
    view.show()
    assert view._spin_timer.isActive()

def test_spinner_timer_does_not_start_while_the_map_is_hidden(setup):
    manager, view = setup
    child = ids(manager)[1]
    view.hide()
    manager._entries[child].loading = True
    view.refresh()
    assert not view._spin_timer.isActive()

def test_reopening_the_map_shows_pages_that_are_still_loading(setup):
    manager, view = setup
    child = ids(manager)[1]
    view.hide()
    manager._on_load_started(child)
    assert not view.item_for(child).loading
    view.show()
    view.open()
    assert view.item_for(child).loading
    assert view._spin_timer.isActive()

def test_spinner_does_not_block_clicks_on_the_card(setup):
    manager, view = setup
    child = ids(manager)[1]
    manager._on_load_started(child)
    item = view.item_for(child)
    spy = QSignalSpy(view.node_activated)
    point = scene_point(view, item, item.icon_rect().center())
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    assert spy.count() == 1 and spy.at(0)[0] == child

def test_loading_pixels_appear_around_the_icon(setup):
    manager, view = setup
    child = ids(manager)[1]
    item = view.item_for(child)

    def ring_dark() -> bool:
        image = view.grab().toImage()
        center = item.icon_rect().center()
        for step in range(0, 360, 10):
            local = QPointF(
                center.x() + item.spinner.radius() * math.cos(math.radians(step)),
                center.y() + item.spinner.radius() * math.sin(math.radians(step)),
            )
            if image.pixelColor(scene_point(view, item, local)).red() < 120:
                return True
        return False

    assert not ring_dark()
    manager._on_load_started(child)
    assert ring_dark()

def test_unseen_background_page_is_marked_as_new_and_clears_the_flag(app):
    manager = PageManager()
    view = MapView(manager)
    view.resize(900, 600)
    try:
        root = manager.open_page("about:blank", load=False)
        background = manager.open_page("about:blank", parent_id=root, activate=False, load=False)
        view.show()
        QTest.qWait(100)
        assert manager.graph.has_unseen
        spy = QSignalSpy(manager.unseen_changed)
        view.open()
        assert view.item_for(background).fresh
        assert not view.item_for(root).fresh
        assert not manager.graph.has_unseen
        assert spy.count() == 1
        view.open()
        assert not view.item_for(background).fresh
    finally:
        view.close()
        manager.stack.close()

def test_fresh_badge_is_drawn_on_the_icon(app):
    manager = PageManager()
    view = MapView(manager)
    view.resize(900, 600)
    try:
        root = manager.open_page("about:blank", load=False)
        background = manager.open_page("about:blank", parent_id=root, activate=False, load=False)
        view.show()
        QTest.qWait(100)
        item_before = None
        view.refresh()
        item_before = view.item_for(background)
        icon = item_before.icon_rect()
        spot = QPointF(icon.right() - 1.0, icon.top() + 1.0)
        plain = color_at(view, scene_point(view, item_before, spot))
        view.open()
        badge = color_at(view, scene_point(view, view.item_for(background), spot))
        assert badge.red() < 80
        assert plain.red() > 150
    finally:
        view.close()
        manager.stack.close()

def test_card_has_a_soft_vertical_gradient_with_effects(setup):
    manager, view = setup
    child = ids(manager)[1]
    item = view.item_for(child)
    rect = item.card_rect()
    top = color_at(view, scene_point(view, item, QPointF(rect.center().x() + 60, rect.top() + 4)))
    bottom = color_at(view, scene_point(view, item, QPointF(rect.center().x() + 60, rect.bottom() - 4)))
    assert top.red() > bottom.red()
    assert top.red() - bottom.red() < 20

def test_flat_mode_has_a_solid_card_and_no_cache(flat_setup):
    manager, view = flat_setup
    child = ids(manager)[1]
    item = view.item_for(child)
    rect = item.card_rect()
    top = color_at(view, scene_point(view, item, QPointF(rect.center().x() + 60, rect.top() + 4)))
    bottom = color_at(view, scene_point(view, item, QPointF(rect.center().x() + 60, rect.bottom() - 4)))
    assert top == bottom == QColor(theme.PALETTE["surface"])
    assert item.cacheMode() == item.CacheMode.NoCache

def test_cards_use_cached_rendering_with_effects(setup):
    manager, view = setup
    item = view.item_for(ids(manager)[1])
    assert item.cacheMode() == item.CacheMode.DeviceCoordinateCache

def test_spinner_is_a_separate_item_outside_the_card_cache(setup):
    manager, view = setup
    item = view.item_for(ids(manager)[1])
    assert item.spinner.parentItem() is item
    assert item.spinner.cacheMode() == item.spinner.CacheMode.NoCache

def card_fills(effects: bool) -> list[str]:
    if not effects:
        return [theme.PALETTE["surface"]]
    return [
        theme.blend("#FFFFFF", 250 / 255, theme.PALETTE["gradient_top"]),
        theme.blend("#F9FAF9", 244 / 255, theme.PALETTE["gradient_bottom"]),
    ]

@pytest.mark.parametrize("effects", [True, False])
def test_card_text_is_readable_in_both_modes(effects):
    for fill in card_fills(effects):
        assert theme.contrast_ratio(theme.PALETTE["text"], fill) >= 7.0
        assert theme.contrast_ratio(theme.PALETTE["text_secondary"], fill) >= 4.5

@pytest.mark.parametrize("effects", [True, False])
def test_active_and_hover_borders_stand_out(effects):
    for fill in card_fills(effects):
        assert theme.contrast_ratio(theme.PALETTE["accent"], fill) >= 3.0
        assert theme.contrast_ratio(theme.PALETTE["text_secondary"], fill) >= 3.0

@pytest.mark.parametrize("background", ["gradient_top", "gradient_bottom", "background"])
def test_connection_lines_have_enough_contrast(background):
    assert theme.contrast_ratio(theme.PALETTE["map_line"], theme.PALETTE[background]) >= 3.0

def test_map_button_draws_the_dot_only_when_unseen(app):
    button = MapButton()
    button.setText("Mapa")
    button.resize(90, 36)
    button.show()
    QTest.qWait(50)
    spot = button.dot_rect().center().toPoint()
    plain = button.grab().toImage().pixelColor(spot)
    assert not button.unseen
    button.set_unseen(True)
    dotted = button.grab().toImage().pixelColor(spot)
    assert button.unseen
    assert dotted == QColor(theme.PALETTE["accent"])
    assert plain != dotted
    assert "segundo plano" in button.toolTip()
    button.set_unseen(False)
    assert button.grab().toImage().pixelColor(spot) == plain
    assert button.toolTip() == tr("map_button.tip")
    button.close()

def test_flat_cards_have_a_clearly_visible_border():
    background = theme.PALETTE["background"]
    soft = theme.contrast_ratio(theme.PALETTE["border"], background)
    strong = theme.contrast_ratio(theme.PALETTE["border_strong"], background)
    assert strong >= 1.8 and strong > soft
    assert theme.contrast_ratio(theme.PALETTE["border_strong"], theme.PALETTE["surface"]) >= 1.8

def darkest_near_top(view, item) -> int:
    rect = item.card_rect()
    image = view.grab().toImage()
    x = scene_point(view, item, QPointF(rect.center().x() + 60, rect.top())).x()
    top = scene_point(view, item, QPointF(rect.center().x() + 60, rect.top())).y()
    return min(image.pixelColor(x, y).red() for y in range(top - 1, top + 4))

def test_flat_card_border_pixel_uses_the_strong_color(flat_setup):
    manager, view = flat_setup
    item = view.item_for(ids(manager)[0])
    border = QColor(theme.PALETTE["border_strong"]).red()
    assert abs(darkest_near_top(view, item) - border) <= 12

def test_effects_cards_keep_the_soft_border(setup):
    manager, view = setup
    item = view.item_for(ids(manager)[0])
    assert darkest_near_top(view, item) > 215

def test_unseen_dot_does_not_cover_the_map_icon(app):
    button = MapButton()
    button.setObjectName("MapButton")
    button.setStyleSheet(theme.stylesheet())
    button.setIcon(icons.icon("map", 20))
    button.setIconSize(QSize(20, 20))
    button.show()
    QTest.qWait(80)
    image = QImage(button.size(), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    button.render(painter, QPoint(0, 0))
    painter.end()
    zone = button.dot_rect().adjusted(-1, -1, 1, 1).toAlignedRect()
    covered = [
        (x, y)
        for x in range(zone.left(), zone.right() + 1)
        for y in range(zone.top(), zone.bottom() + 1)
        if image.pixelColor(x, y).red() < 150
    ]
    assert covered == []
    button.close()

def test_map_icon_is_drawn_and_has_a_disabled_variant(app):
    normal = icons.icon("map", 20).pixmap(20, QIcon.Mode.Normal, QIcon.State.Off).toImage()
    disabled = icons.icon("map", 20).pixmap(20, QIcon.Mode.Disabled, QIcon.State.Off).toImage()
    assert normal != disabled
