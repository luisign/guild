import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QEnterEvent, QImage, QRegion, QWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from guild.ui.main_window import MainWindow
from guild.ui.theme import PALETTE, effects_enabled
from guild.ui.window_chrome import (
    GRIP_EDGES,
    RESIZE_CORNER,
    RESIZE_MARGIN,
    WINDOW_MARGIN,
    WINDOW_RADIUS,
    DragArea,
    RoundedBody,
    TopBar,
    WindowChrome,
    cursor_for,
    grip_metrics,
    grip_rect,
    rounded_region,
    top_rounded_path,
)
from tests.helpers import show_and_settle, wait_until

LEFT = Qt.MouseButton.LeftButton
RIGHT = Qt.MouseButton.RightButton
NO_MOD = Qt.KeyboardModifier.NoModifier
Edge = Qt.Edge

def release(win) -> None:
    win.close()
    win.deleteLater()
    QTest.qWait(50)
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

@pytest.fixture
def window(app):
    win = MainWindow()
    win.resize(1000, 700)
    show_and_settle(win)
    yield win
    release(win)

@pytest.fixture
def calls(monkeypatch):
    recorded = {"move": 0, "resize": []}
    monkeypatch.setattr(QWindow, "startSystemMove", lambda self: recorded.__setitem__("move", recorded["move"] + 1) or True)
    monkeypatch.setattr(QWindow, "startSystemResize", lambda self, edges: recorded["resize"].append(edges) or True)
    return recorded

def center_in_bar(window, widget) -> QPoint:
    return widget.mapTo(window.top_bar, widget.rect().center())

def press(window, point: QPoint, button=LEFT) -> None:
    QTest.mousePress(window.top_bar, button, NO_MOD, point)
    QTest.mouseRelease(window.top_bar, button, NO_MOD, point)

def grip_for(window, edges):
    return next(g for g in window.chrome.grips if g.edges == edges)

def test_window_is_frameless_and_keeps_its_title_for_the_system(window):
    assert window.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert window.windowTitle() == "Guild" or window.windowTitle().endswith("Guild")

def test_the_three_buttons_sit_at_the_right_end_of_the_bar(window):
    controls = window.chrome.controls
    assert controls.parent() is window.top_bar
    buttons = [controls.minimize_button, controls.maximize_button, controls.close_button]
    xs = [b.mapTo(window.top_bar, QPoint(0, 0)).x() for b in buttons]
    assert xs == sorted(xs)
    assert xs[0] > window.menu_button.mapTo(window.top_bar, QPoint(0, 0)).x()
    assert buttons[-1].mapTo(window.top_bar, buttons[-1].rect().bottomRight()).x() <= window.top_bar.width()
    assert [b.toolTip() for b in buttons] == ["Minimizar", "Maximizar", "Fechar"]
    assert [b.accessibleName() for b in buttons] == ["Minimizar", "Maximizar", "Fechar"]
    assert all(not b.icon().isNull() for b in buttons)
    assert all(b.height() == b.width() for b in buttons)

def test_close_button_closes_the_window(window):
    closed = []
    window.closed.connect(closed.append)
    window.chrome.controls.close_button.click()
    assert not window.isVisible()
    assert closed == [window]

def test_minimize_button_minimizes(window):
    window.chrome.controls.minimize_button.click()
    assert wait_until(lambda: window.isMinimized(), 3000)
    window.showNormal()

def test_maximize_button_toggles_and_changes_icon_and_tooltip(window):
    controls = window.chrome.controls
    before = controls.maximize_button.icon().pixmap(18).toImage()
    controls.maximize_button.click()
    assert wait_until(lambda: window.isMaximized(), 3000)
    assert wait_until(lambda: controls.maximize_button.toolTip() == "Restaurar", 3000)
    assert controls.maximize_button.accessibleName() == "Restaurar"
    assert controls.maximize_button.icon().pixmap(18).toImage() != before
    controls.maximize_button.click()
    assert wait_until(lambda: not window.isMaximized(), 3000)
    assert wait_until(lambda: controls.maximize_button.toolTip() == "Maximizar", 3000)
    assert controls.maximize_button.icon().pixmap(18).toImage() == before

def test_controls_are_hidden_in_full_screen_and_come_back(window):
    window.showFullScreen()
    assert wait_until(lambda: window.isFullScreen(), 3000)
    assert wait_until(lambda: not window.chrome.controls.isVisible(), 3000)
    window.showNormal()
    assert wait_until(lambda: window.chrome.controls.isVisible(), 3000)

def test_close_button_hover_icon_is_white_and_restored_on_leave(window):
    button = window.chrome.controls.close_button
    normal = button.icon().pixmap(18).toImage()
    QApplication.sendEvent(button, QEnterEvent(button.rect().center(), button.rect().center(), button.rect().center()))
    hovered = button.icon().pixmap(18).toImage()
    assert hovered != normal
    solid = [hovered.pixelColor(x, y) for x in range(hovered.width()) for y in range(hovered.height()) if hovered.pixelColor(x, y).alpha() > 200]
    assert solid and all(c.red() > 240 and c.green() > 240 and c.blue() > 240 for c in solid)
    QApplication.sendEvent(button, QEvent(QEvent.Type.Leave))
    assert button.icon().pixmap(18).toImage() == normal

def test_pressing_the_empty_parts_of_the_bar_starts_a_system_move(window, calls):
    areas = window.top_bar.findChildren(DragArea)
    assert len(areas) == 2
    for area in areas:
        press(window, center_in_bar(window, area))
    press(window, QPoint(2, 2))
    assert calls["move"] == 3

def test_drag_areas_are_on_both_sides_of_the_address_field(window):
    left, right = sorted(window.top_bar.findChildren(DragArea), key=lambda a: a.x())
    assert left.mapTo(window.top_bar, QPoint(0, 0)).x() < window.address_field.mapTo(window.top_bar, QPoint(0, 0)).x()
    assert right.mapTo(window.top_bar, QPoint(0, 0)).x() > window.address_field.mapTo(window.top_bar, QPoint(0, 0)).x()
    assert left.width() > 8 and right.width() > 8

def test_pressing_controls_and_the_address_field_does_not_move_the_window(window, calls):
    window.security_label.setText("Não seguro")
    window.security_label.show()
    QTest.qWait(50)
    widgets = [
        window.back_button,
        window.forward_button,
        window.reload_button,
        window.map_button,
        window.address,
        window.star_button,
        window.menu_button,
        window.security_label,
        window.chrome.controls.minimize_button,
        window.chrome.controls.maximize_button,
    ]
    for widget in widgets:
        press(window, center_in_bar(window, widget))
    window.showNormal()
    assert calls["move"] == 0

def test_only_the_left_button_moves_the_window(window, calls):
    area = window.top_bar.findChildren(DragArea)[0]
    press(window, center_in_bar(window, area), RIGHT)
    press(window, center_in_bar(window, area), Qt.MouseButton.MiddleButton)
    assert calls["move"] == 0

def test_no_move_in_full_screen(window, calls):
    window.showFullScreen()
    assert wait_until(lambda: window.isFullScreen(), 3000)
    area = window.top_bar.findChildren(DragArea)[0]
    press(window, center_in_bar(window, area))
    assert calls["move"] == 0
    window.showNormal()

def test_double_click_on_the_empty_bar_maximizes_and_restores(window, calls):
    area = window.top_bar.findChildren(DragArea)[0]
    point = center_in_bar(window, area)
    QTest.mouseDClick(window.top_bar, LEFT, NO_MOD, point)
    assert wait_until(lambda: window.isMaximized(), 3000)
    QTest.mouseDClick(window.top_bar, LEFT, NO_MOD, point)
    assert wait_until(lambda: not window.isMaximized(), 3000)

def test_double_click_on_a_button_or_the_field_does_not_maximize(window, calls):
    for widget in (window.map_button, window.address_field, window.back_button):
        QTest.mouseDClick(window.top_bar, LEFT, NO_MOD, center_in_bar(window, widget))
    QTest.qWait(150)
    assert not window.isMaximized()

def test_eight_grips_with_the_right_cursors(window):
    assert len(window.chrome.grips) == 8
    assert {g.edges for g in window.chrome.grips} == set(GRIP_EDGES)
    assert grip_for(window, Edge.LeftEdge).cursor().shape() == Qt.CursorShape.SizeHorCursor
    assert grip_for(window, Edge.RightEdge).cursor().shape() == Qt.CursorShape.SizeHorCursor
    assert grip_for(window, Edge.TopEdge).cursor().shape() == Qt.CursorShape.SizeVerCursor
    assert grip_for(window, Edge.BottomEdge).cursor().shape() == Qt.CursorShape.SizeVerCursor
    assert grip_for(window, Edge.LeftEdge | Edge.TopEdge).cursor().shape() == Qt.CursorShape.SizeFDiagCursor
    assert grip_for(window, Edge.RightEdge | Edge.BottomEdge).cursor().shape() == Qt.CursorShape.SizeFDiagCursor
    assert grip_for(window, Edge.RightEdge | Edge.TopEdge).cursor().shape() == Qt.CursorShape.SizeBDiagCursor
    assert grip_for(window, Edge.LeftEdge | Edge.BottomEdge).cursor().shape() == Qt.CursorShape.SizeBDiagCursor
    assert cursor_for(Edge.LeftEdge) == Qt.CursorShape.SizeHorCursor

def test_grip_geometry_hugs_the_window_edges(window):
    margin, corner_size = grip_metrics(WINDOW_MARGIN)
    width, height = window.width(), window.height()
    left = grip_for(window, Edge.LeftEdge).geometry()
    assert (left.x(), left.width()) == (0, margin) and left.height() == height - 2 * corner_size
    right = grip_for(window, Edge.RightEdge).geometry()
    assert (right.x(), right.width()) == (width - margin, margin)
    top = grip_for(window, Edge.TopEdge).geometry()
    assert (top.y(), top.height()) == (0, margin) and top.width() == width - 2 * corner_size
    bottom = grip_for(window, Edge.BottomEdge).geometry()
    assert (bottom.y(), bottom.height()) == (height - margin, margin)
    corner = grip_for(window, Edge.RightEdge | Edge.BottomEdge).geometry()
    assert (corner.x(), corner.y()) == (width - corner_size, height - corner_size)
    assert corner.size() == QSize(corner_size, corner_size)

def test_grips_follow_the_window_size(window):
    margin, _ = grip_metrics(WINDOW_MARGIN)
    window.resize(800, 600)
    QTest.qWait(100)
    assert grip_for(window, Edge.RightEdge).geometry().x() == window.width() - margin
    assert grip_for(window, Edge.BottomEdge).geometry().y() == window.height() - margin

def test_grip_metrics_reach_beyond_the_margin_and_fall_back_without_it():
    assert grip_metrics(0) == (RESIZE_MARGIN, RESIZE_CORNER)
    margin, corner = grip_metrics(WINDOW_MARGIN)
    assert margin > WINDOW_MARGIN
    assert corner > RESIZE_CORNER

def test_the_window_is_translucent_and_the_page_sits_inside_the_margin(window):
    assert window.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    frame = window.chrome.frame
    assert frame is window.centralWidget()
    assert frame.margin == WINDOW_MARGIN
    body = frame.findChild(QWidget, "WindowBody")
    assert body.geometry().topLeft() == QPoint(WINDOW_MARGIN, WINDOW_MARGIN)
    assert body.geometry().size() == QSize(window.width() - 2 * WINDOW_MARGIN, window.height() - 2 * WINDOW_MARGIN)

def test_every_pixel_of_the_transparent_ring_belongs_to_a_grip(window):
    width, height = window.width(), window.height()
    points = [
        (x, y)
        for x in range(0, width, 7)
        for y in range(0, height, 7)
        if x < WINDOW_MARGIN or y < WINDOW_MARGIN or x >= width - WINDOW_MARGIN or y >= height - WINDOW_MARGIN
    ]
    assert points
    for x, y in points:
        assert window.childAt(QPoint(x, y)) in window.chrome.grips

def test_the_ring_is_transparent_and_the_body_is_opaque(window):
    frame = window.chrome.frame
    image = QImage(frame.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    frame.render(image, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren)
    edge = image.pixelColor(0, window.height() // 2)
    inner = image.pixelColor(WINDOW_MARGIN - 1, window.height() // 2)
    body = image.pixelColor(window.width() // 2, window.height() // 2)
    assert body.alpha() == 255
    assert edge.alpha() <= 2
    if effects_enabled():
        assert edge.alpha() < inner.alpha() < 255
    else:
        assert inner.alpha() == 0

def test_the_margin_goes_away_when_maximized_and_returns_after_restore(window):
    frame = window.chrome.frame
    window.showMaximized()
    assert wait_until(lambda: frame.margin == 0, 3000)
    body = frame.findChild(QWidget, "WindowBody")
    assert wait_until(lambda: body.geometry().topLeft() == QPoint(0, 0), 3000)
    window.showNormal()
    assert wait_until(lambda: frame.margin == WINDOW_MARGIN, 3000)

def test_without_a_margin_the_window_stays_opaque_and_unwrapped(app):
    win = MainWindow()
    chrome = WindowChrome(win, TopBar(), margin=0)
    body = QWidget()
    assert chrome.wrap(body) is body
    assert chrome.frame is None
    assert chrome.current_margin() == 0
    win.close()

def test_grips_cover_every_border_pixel_exactly_once_and_nothing_inside():
    size = QSize(300, 200)
    rects = [grip_rect(edges, size) for edges in GRIP_EDGES]
    for x in range(size.width()):
        for y in range(size.height()):
            hits = sum(1 for r in rects if r.contains(x, y))
            on_border = x < RESIZE_MARGIN or y < RESIZE_MARGIN or x >= 300 - RESIZE_MARGIN or y >= 200 - RESIZE_MARGIN
            if on_border:
                assert hits == 1, (x, y)
            else:
                assert hits <= 1, (x, y)
            in_corner = (x < RESIZE_CORNER or x >= 300 - RESIZE_CORNER) and (y < RESIZE_CORNER or y >= 200 - RESIZE_CORNER)
            if not on_border and not in_corner:
                assert hits == 0, (x, y)

def test_pressing_a_grip_starts_a_system_resize_with_its_edges(window, calls):
    for edges in GRIP_EDGES:
        grip = grip_for(window, edges)
        QTest.mouseClick(grip, LEFT, NO_MOD, grip.rect().center())
    assert calls["resize"] == list(GRIP_EDGES)

def test_right_click_on_a_grip_does_not_resize(window, calls):
    grip = grip_for(window, Edge.LeftEdge)
    QTest.mouseClick(grip, RIGHT, NO_MOD, grip.rect().center())
    assert calls["resize"] == []

def test_grips_are_above_the_page_and_the_bar(window):
    children = window.children()
    grips = window.chrome.grips
    central = window.centralWidget()
    assert all(children.index(g) > children.index(central) for g in grips)
    assert all(g.isVisible() for g in grips)
    for grip in grips:
        center = grip.geometry().center()
        assert window.childAt(center) is grip

def test_grips_disappear_when_maximized_and_return_after_restore(window):
    window.showMaximized()
    assert wait_until(lambda: window.isMaximized(), 3000)
    assert wait_until(lambda: not any(g.isVisible() for g in window.chrome.grips), 3000)
    window.showNormal()
    assert wait_until(lambda: all(g.isVisible() for g in window.chrome.grips), 3000)

def test_grips_disappear_in_full_screen(window):
    window.showFullScreen()
    assert wait_until(lambda: window.isFullScreen(), 3000)
    assert wait_until(lambda: not any(g.isVisible() for g in window.chrome.grips), 3000)
    window.showNormal()
    assert wait_until(lambda: all(g.isVisible() for g in window.chrome.grips), 3000)

def test_new_windows_get_their_own_controls_and_grips(app):
    first, second = MainWindow(), MainWindow()
    show_and_settle(first)
    show_and_settle(second)
    assert first.chrome is not second.chrome
    assert first.chrome.controls is not second.chrome.controls
    second.chrome.controls.close_button.click()
    assert first.isVisible() and not second.isVisible()
    first.close()

def test_double_click_on_the_bar_does_not_leave_full_screen(window, calls):
    window.showFullScreen()
    assert wait_until(lambda: window.isFullScreen(), 3000)
    area = window.top_bar.findChildren(DragArea)[0]
    QTest.mouseDClick(window.top_bar, LEFT, NO_MOD, center_in_bar(window, area))
    QTest.qWait(200)
    assert window.isFullScreen()
    window.showNormal()

def render_frame(window) -> QImage:
    frame = window.chrome.frame
    image = QImage(frame.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    frame.render(image, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren)
    return image

def test_the_region_of_a_rounded_body_cuts_the_top_corners_and_keeps_the_rest():
    region = rounded_region(QSize(200, 120), 16)
    assert not region.contains(QPoint(0, 0))
    assert not region.contains(QPoint(199, 0))
    assert not region.contains(QPoint(2, 2))
    assert not region.contains(QPoint(197, 2))
    assert not region.contains(QPoint(0, 3))
    assert region.contains(QPoint(0, 119))
    assert region.contains(QPoint(199, 119))
    assert region.contains(QPoint(1, 118))
    assert region.contains(QPoint(198, 118))
    assert region.contains(QPoint(100, 60))
    assert region.contains(QPoint(16, 0))
    assert region.contains(QPoint(183, 0))
    assert region.contains(QPoint(0, 17))
    assert region.contains(QPoint(0, 60))
    assert region.contains(QPoint(100, 0))
    assert region.contains(QPoint(100, 119))
    assert region.contains(QPoint(199, 60))
    assert region.boundingRect().size() == QSize(200, 120)

def test_the_top_rounded_path_has_square_bottom_corners_and_handles_extremes():
    path = top_rounded_path(QRectF(0, 0, 100, 60), 12)
    assert path.contains(QPointF(1, 59))
    assert path.contains(QPointF(99, 59))
    assert not path.contains(QPointF(1, 1))
    assert not path.contains(QPointF(99, 1))
    assert path.contains(QPointF(50, 1))
    flat = top_rounded_path(QRectF(0, 0, 100, 60), 0)
    assert flat.contains(QPointF(1, 1)) and flat.contains(QPointF(99, 59))
    huge = top_rounded_path(QRectF(0, 0, 40, 60), 500)
    assert huge.contains(QPointF(20, 30)) and huge.contains(QPointF(1, 59))
    assert not huge.contains(QPointF(1, 1))

def test_a_bigger_radius_cuts_more_of_the_corner():
    small = rounded_region(QSize(200, 120), 8)
    big = rounded_region(QSize(200, 120), 24)
    assert small.contains(QPoint(5, 5)) and not big.contains(QPoint(5, 5))
    assert small.contains(QPoint(8, 3)) and not big.contains(QPoint(8, 3))

def test_the_body_has_rounded_corners_and_the_frame_follows(window):
    body = window.chrome.body
    assert isinstance(body, RoundedBody)
    assert body is window.chrome.frame.findChild(QWidget, "WindowBody")
    assert body.radius == WINDOW_RADIUS
    assert window.chrome.frame.radius == WINDOW_RADIUS
    assert not body.mask().isEmpty()
    mask = body.mask()
    assert not mask.contains(QPoint(0, 0))
    assert not mask.contains(QPoint(body.width() - 1, 0))
    assert mask.contains(QPoint(0, body.height() - 1))
    assert mask.contains(QPoint(body.width() - 1, body.height() - 1))
    assert mask.contains(QPoint(body.width() // 2, body.height() // 2))
    assert mask.contains(QPoint(WINDOW_RADIUS, 0))

def test_the_rounded_corners_follow_the_window_size(window):
    window.resize(820, 540)
    body = window.chrome.body
    assert wait_until(lambda: body.width() == 820 - 2 * WINDOW_MARGIN, 3000)
    mask = body.mask()
    assert not mask.contains(QPoint(body.width() - 1, 0))
    assert mask.contains(QPoint(body.width() - 1, body.height() - 1))
    assert mask.contains(QPoint(body.width() - 1 - WINDOW_RADIUS, 0))
    assert mask.boundingRect().size() == body.size()

def test_the_top_corners_are_see_through_and_the_bottom_corners_and_edges_are_not(window):
    image = render_frame(window)
    left, top = WINDOW_MARGIN, WINDOW_MARGIN
    right, bottom = window.width() - WINDOW_MARGIN - 1, window.height() - WINDOW_MARGIN - 1
    for x, y in ((left, top), (right, top)):
        assert image.pixelColor(x, y).alpha() < 128, (x, y)
    middle_x, middle_y = window.width() // 2, window.height() // 2
    for x, y in ((left, bottom), (right, bottom), (left, middle_y), (right, middle_y), (middle_x, bottom)):
        assert image.pixelColor(x, y).alpha() == 255, (x, y)
    assert image.pixelColor(left + WINDOW_RADIUS, top).alpha() == 255
    assert image.pixelColor(left, top + WINDOW_RADIUS).alpha() == 255

def test_the_shadow_follows_the_curve_of_the_corner(window):
    if not effects_enabled():
        pytest.skip("sem efeitos não há sombra")
    image = render_frame(window)
    straight = image.pixelColor(WINDOW_MARGIN - 1, window.height() // 2).alpha()
    corner = image.pixelColor(WINDOW_MARGIN - 1, WINDOW_MARGIN - 1).alpha()
    assert straight > 0
    assert corner * 2 < straight
    far = image.pixelColor(WINDOW_MARGIN - 1, WINDOW_MARGIN + WINDOW_RADIUS).alpha()
    assert far > corner
    below = window.height() - WINDOW_MARGIN
    square = image.pixelColor(WINDOW_MARGIN - 1, below).alpha()
    assert square > corner * 2
    assert image.pixelColor(window.width() - WINDOW_MARGIN, below).alpha() > corner * 2

def test_the_edge_of_the_curve_is_smooth_not_stair_stepped(window, monkeypatch):
    monkeypatch.setenv("GUILD_NO_EFFECTS", "1")
    image = render_frame(window)
    soft = 0
    for x in range(WINDOW_MARGIN, WINDOW_MARGIN + WINDOW_RADIUS):
        for y in range(WINDOW_MARGIN, WINDOW_MARGIN + WINDOW_RADIUS):
            if 0 < image.pixelColor(x, y).alpha() < 255:
                soft += 1
    assert soft >= 6

def test_the_corners_become_square_when_maximized_and_round_again_after_restore(window):
    window.showMaximized()
    body = window.chrome.body
    assert wait_until(lambda: body.radius == 0 and window.chrome.frame.radius == 0, 3000)
    assert body.mask().isEmpty()
    window.showNormal()
    assert wait_until(lambda: body.radius == WINDOW_RADIUS and window.chrome.frame.radius == WINDOW_RADIUS, 3000)
    assert not body.mask().isEmpty()
    assert not body.mask().contains(QPoint(0, 0))

def test_the_corners_become_square_in_full_screen(window):
    window.showFullScreen()
    assert wait_until(lambda: window.chrome.body.radius == 0, 3000)
    assert window.chrome.body.mask().isEmpty()
    window.showNormal()
    assert wait_until(lambda: window.chrome.body.radius == WINDOW_RADIUS, 3000)

def test_a_private_window_has_the_same_rounded_corners(app):
    from guild.ui.browser_profile import create_private_profile

    win = MainWindow(profile=create_private_profile(), private=True)
    win.resize(900, 600)
    show_and_settle(win)
    assert win.chrome.body.radius == WINDOW_RADIUS
    assert not win.chrome.body.mask().contains(QPoint(0, 0))
    release(win)

def test_without_a_margin_nothing_is_rounded(app):
    win = MainWindow()
    chrome = WindowChrome(win, TopBar(), margin=0)
    body = RoundedBody()
    assert chrome.wrap(body) is body
    assert chrome.body is None
    assert body.radius == 0
    assert body.mask().isEmpty()
    release(win)

def test_a_plain_widget_can_still_be_wrapped_and_keeps_square_corners(app):
    win = MainWindow()
    chrome = WindowChrome(win, TopBar(), margin=WINDOW_MARGIN)
    body = QWidget()
    frame = chrome.wrap(body)
    assert chrome.body is None
    assert chrome.frame is frame
    assert frame.radius == chrome.current_radius()
    release(win)

def test_the_radius_of_a_body_can_be_set_and_cleared(app):
    body = RoundedBody()
    body.resize(120, 80)
    body.set_radius(12)
    assert not body.mask().isEmpty()
    body.set_radius(12)
    assert body.radius == 12
    body.set_radius(0)
    assert body.mask().isEmpty()

def render_body(window) -> QImage:
    body = window.chrome.body
    image = QImage(body.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    body.render(image, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawWindowBackground)
    return image

def test_the_body_paints_its_own_edge_so_no_pixel_is_left_to_the_frame(window):
    image = render_body(window)
    width, height = image.width(), image.height()
    middle_x, middle_y = width // 2, height // 2
    border = QColor(PALETTE["border"])
    for x, y in ((0, middle_y), (width - 1, middle_y), (middle_x, 0), (middle_x, height - 1)):
        pixel = image.pixelColor(x, y)
        assert pixel.alpha() == 255, (x, y)
        assert (pixel.red(), pixel.green(), pixel.blue()) == (border.red(), border.green(), border.blue()), (x, y)
    assert image.pixelColor(0, 0).alpha() < 128
    assert image.pixelColor(width - 1, 0).alpha() < 128
    assert image.pixelColor(0, height - 1).alpha() == 255
    assert image.pixelColor(width - 1, height - 1).alpha() == 255
    assert image.pixelColor(middle_x, middle_y).alpha() == 255

def test_the_body_fills_itself_flat_when_there_are_no_corners(app):
    body = RoundedBody()
    body.resize(80, 60)
    image = QImage(body.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    body.render(image, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawWindowBackground)
    expected = QColor(PALETTE["gradient_top" if effects_enabled() else "background"])
    for point in ((0, 0), (79, 0), (40, 0)):
        pixel = image.pixelColor(*point)
        assert pixel.alpha() == 255, point
        assert (pixel.red(), pixel.green(), pixel.blue()) == (expected.red(), expected.green(), expected.blue()), point
    for point in ((0, 59), (79, 59), (40, 30)):
        assert image.pixelColor(*point).alpha() == 255, point

def test_the_body_background_is_a_gradient_with_effects_and_flat_without(window, monkeypatch):
    monkeypatch.setenv("GUILD_NO_EFFECTS", "")
    image = render_body(window)
    x = image.width() // 2
    top = image.pixelColor(x, 3)
    bottom = image.pixelColor(x, image.height() - 4)
    gradient_top, gradient_bottom = QColor(PALETTE["gradient_top"]), QColor(PALETTE["gradient_bottom"])
    assert abs(top.red() - gradient_top.red()) <= 3
    assert abs(bottom.red() - gradient_bottom.red()) <= 3
    assert top.red() > bottom.red()
    monkeypatch.setenv("GUILD_NO_EFFECTS", "1")
    flat = render_body(window)
    background = QColor(PALETTE["background"])
    for y in (3, flat.height() // 2, flat.height() - 4):
        pixel = flat.pixelColor(x, y)
        assert (pixel.red(), pixel.green(), pixel.blue()) == (background.red(), background.green(), background.blue())

def page_corners(window, widget) -> list[QPoint]:
    body = window.chrome.body
    rect = widget.contentsRect() if hasattr(widget, "contentsRect") else widget.rect()
    top_left = widget.mapTo(body, rect.topLeft())
    bottom_right = widget.mapTo(body, rect.bottomRight())
    return [
        top_left,
        QPoint(bottom_right.x(), top_left.y()),
        QPoint(top_left.x(), bottom_right.y()),
        bottom_right,
    ]

def test_the_page_never_reaches_the_cut_corners(window):
    mask = window.chrome.body.mask()
    for widget in (window.manager.stack, window.map_view):
        window.content.setCurrentWidget(widget)
        QTest.qWait(50)
        for point in page_corners(window, widget):
            assert mask.contains(point), (widget, point)

def body_rect_of(window, widget) -> QRect:
    body = window.chrome.body
    return QRect(widget.mapTo(body, QPoint(0, 0)), widget.size())

def test_the_page_fills_the_sides_and_the_bottom_of_the_window_with_no_strip(window):
    body = window.chrome.body
    area = body_rect_of(window, window.content)
    assert area.left() == 0
    assert area.right() == body.width() - 1
    assert area.bottom() == body.height() - 1
    margins = window.content.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (0, 0, 0, 0)
    for widget in (window.manager.stack, window.map_view):
        window.content.setCurrentWidget(widget)
        QTest.qWait(50)
        assert body_rect_of(window, widget) == area

def test_the_page_keeps_filling_the_window_after_a_resize(window):
    window.resize(760, 480)
    body = window.chrome.body
    assert wait_until(lambda: body.width() == 760 - 2 * WINDOW_MARGIN, 3000)
    area = body_rect_of(window, window.content)
    assert (area.left(), area.right(), area.bottom()) == (0, body.width() - 1, body.height() - 1)

def test_the_bar_keeps_its_place_inside_the_body(window):
    body = window.chrome.body
    bar = body_rect_of(window, window.top_bar)
    assert bar.left() == 2
    assert bar.right() == body.width() - 3
    assert bar.top() == 2
    assert body_rect_of(window, window.content).top() == bar.bottom() + 1

def test_the_page_fills_the_whole_window_when_maximized_and_after_restore(window):
    window.showMaximized()
    assert wait_until(lambda: window.chrome.body.radius == 0, 3000)
    body = window.chrome.body
    assert wait_until(lambda: body_rect_of(window, window.content).right() == body.width() - 1, 3000)
    assert body_rect_of(window, window.content).bottom() == body.height() - 1
    window.showNormal()
    assert wait_until(lambda: window.chrome.body.radius == WINDOW_RADIUS, 3000)
    assert wait_until(lambda: body_rect_of(window, window.content).right() == body.width() - 1, 3000)
    assert body_rect_of(window, window.content).bottom() == body.height() - 1
