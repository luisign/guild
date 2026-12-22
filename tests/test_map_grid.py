import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")
import math
import re
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QTransform
from PySide6.QtTest import QTest
from guild.core.page_manager import PageManager
from guild.ui import theme
from guild.ui.map_view import (
    GRID_DOT_MAX,
    GRID_DOT_MIN,
    GRID_FULL,
    GRID_HIDE,
    GRID_MAX_DOTS,
    GRID_STEP,
    MAX_ZOOM,
    MIN_ZOOM,
    MapView,
    grid_dot_radius,
    grid_plan,
    grid_points,
)

ZOOMS = [MIN_ZOOM * 1.05**i for i in range(int(math.log(MAX_ZOOM / MIN_ZOOM, 1.05)) + 1)]

def build(app, monkeypatch=None, effects=True):
    if monkeypatch is not None:
        monkeypatch.setattr(theme, "effects_enabled", lambda: effects)
    manager = PageManager()
    view = MapView(manager)
    view.resize(900, 600)
    root = manager.open_page("about:blank", load=False)
    manager.graph.update(root, title="Início", url="https://www.exemplo.com/")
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

def set_zoom(view, zoom):
    center = view.mapToScene(view.viewport().rect().center())
    view.resetTransform()
    view.scale(zoom, zoom)
    view.centerOn(center)
    QTest.qWait(40)

def image_of(view):
    return view.grab().toImage()

def lattice_point(view, step, corner=QPoint(60, 60)):
    scene = view.mapToScene(corner)
    ix, iy = round(scene.x() / step), round(scene.y() / step)
    return ix, iy, view.mapFromScene(QPointF(ix * step, iy * step))

def strongest_dot_delta(image, point, background):
    best = 0
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            color = image.pixelColor(point.x() + dx, point.y() + dy)
            best = max(best, abs(color.lightness() - background.lightness()))
    return best

def lattice_dot_deltas(view, step, indexes):
    image = image_of(view)
    background = QColor(theme.PALETTE["background"])
    result = []
    for ix, iy in indexes:
        point = view.mapFromScene(QPointF(ix * step, iy * step))
        result.append(strongest_dot_delta(image, point, background))
    return result

def free_corner_indexes(view, step, parity):
    scene = view.mapToScene(QPoint(60, 60))
    base_x, base_y = round(scene.x() / step), round(scene.y() / step)
    for dx in range(0, 6):
        for dy in range(0, 6):
            ix, iy = base_x + dx, base_y + dy
            if (ix % 2, iy % 2) == parity:
                return ix, iy
    raise AssertionError("sem ponto livre")

def test_at_normal_zoom_the_dots_are_one_step_apart_with_no_finer_level():
    assert grid_plan(1.0) == (GRID_STEP, 0.0)

@pytest.mark.parametrize("zoom", ZOOMS)
def test_dots_never_get_closer_than_the_minimum_on_screen_spacing(zoom):
    step, fade = grid_plan(zoom)
    assert step * zoom >= GRID_FULL - 1e-9
    assert 0.0 <= fade <= 1.0

@pytest.mark.parametrize("zoom", ZOOMS)
def test_the_step_is_always_a_power_of_two_times_the_base_step(zoom):
    step, _ = grid_plan(zoom)
    ratio = step / GRID_STEP
    assert ratio >= 1.0 and math.log2(ratio) == int(math.log2(ratio))

@pytest.mark.parametrize("zoom", ZOOMS)
def test_the_coarse_spacing_stays_in_a_comfortable_range(zoom):
    step, _ = grid_plan(zoom)
    if step > GRID_STEP:
        assert GRID_FULL <= step * zoom < 2 * GRID_FULL + 1e-9

def test_zooming_out_never_makes_the_grid_denser():
    steps = [grid_plan(zoom)[0] for zoom in ZOOMS]
    assert steps == sorted(steps, reverse=True)

def test_the_finer_level_fades_in_smoothly_while_zooming_in():
    previous = None
    for zoom in [0.25 + i * 0.0025 for i in range(0, 240)]:
        step, fade = grid_plan(zoom)
        if previous is not None and previous[0] == step:
            assert fade >= previous[1] - 1e-9
            assert fade - previous[1] < 0.05
        previous = (step, fade)

def test_the_grid_is_continuous_across_a_change_of_level():
    boundary = GRID_FULL / GRID_STEP
    below_step, below_fade = grid_plan(boundary - 1e-6)
    above_step, above_fade = grid_plan(boundary + 1e-6)
    assert below_step == 2 * above_step
    assert below_fade == pytest.approx(1.0, abs=1e-3)
    assert above_fade == 0.0

def test_the_finer_level_is_invisible_when_its_dots_would_be_too_close():
    zoom = GRID_FULL / (2 * GRID_STEP) * 1.0001
    step, fade = grid_plan(zoom)
    assert step == 2 * GRID_STEP
    assert step * zoom / 2 == pytest.approx(GRID_HIDE, rel=1e-3)
    assert fade == pytest.approx(0.0, abs=1e-3)

def test_the_minimum_zoom_still_has_a_grid_with_the_finer_level_nearly_hidden():
    step, fade = grid_plan(MIN_ZOOM)
    assert step == GRID_STEP * 4
    assert fade == pytest.approx((step * MIN_ZOOM / 2 - GRID_HIDE) / (GRID_FULL - GRID_HIDE))
    assert 0.0 < fade < 0.5

def test_the_maximum_zoom_keeps_a_single_level():
    assert grid_plan(MAX_ZOOM) == (GRID_STEP, 0.0)

def test_dot_radius_is_clamped_and_grows_with_zoom():
    assert grid_dot_radius(0.01) == pytest.approx(GRID_DOT_MIN)
    assert grid_dot_radius(100.0) == pytest.approx(GRID_DOT_MAX)
    values = [grid_dot_radius(zoom) for zoom in ZOOMS]
    assert values == sorted(values)
    assert all(GRID_DOT_MIN <= value <= GRID_DOT_MAX for value in values)
    assert grid_dot_radius(1.0) == pytest.approx(1.0)
    assert grid_dot_radius(1.44) == pytest.approx(1.2)
    assert grid_dot_radius(0.81) == pytest.approx(0.9)

def test_points_cover_the_area_at_every_step_multiple():
    points = grid_points(QRectF(0, 0, 48, 48), 24.0, QTransform())
    coordinates = {(p.x() - 0.5, p.y() - 0.5) for p in points}
    assert coordinates == {(x, y) for x in (0.0, 24.0, 48.0) for y in (0.0, 24.0, 48.0)}

def test_points_include_negative_coordinates():
    points = grid_points(QRectF(-30, -30, 30, 30), 24.0, QTransform())
    coordinates = {(p.x() - 0.5, p.y() - 0.5) for p in points}
    assert (-24.0, -24.0) in coordinates and (0.0, 0.0) in coordinates
    assert all(-30 - 24.0 <= x <= 24.0 and -30 - 24.0 <= y <= 24.0 for x, y in coordinates)

def test_skip_coarse_leaves_out_the_points_of_the_coarser_lattice():
    area = QRectF(0, 0, 96, 96)
    fine = grid_points(area, 12.0, QTransform(), skip_coarse=True)
    coarse = grid_points(area, 24.0, QTransform())
    fine_set = {(p.x(), p.y()) for p in fine}
    coarse_set = {(p.x(), p.y()) for p in coarse}
    assert fine_set and coarse_set
    assert not fine_set & coarse_set
    everything = grid_points(area, 12.0, QTransform())
    assert len(fine) == len(everything) - len(coarse)

def test_points_follow_the_view_transform_and_land_on_pixel_centers():
    transform = QTransform().translate(37.3, -12.8).scale(1.5, 1.5)
    points = grid_points(QRectF(0, 0, 100, 100), 24.0, transform)
    assert len(points) > 0
    for p in points:
        assert p.x() - 0.5 == int(p.x() - 0.5)
        assert p.y() - 0.5 == int(p.y() - 0.5)
    assert points[0] == QPointF(37.5, -12.5)

def test_an_absurdly_large_area_draws_nothing_instead_of_hanging():
    assert len(grid_points(QRectF(-1e6, -1e6, 2e6, 2e6), 24.0, QTransform())) == 0
    just_fits = QRectF(0, 0, 24.0 * 150, 24.0 * 150)
    assert 0 < len(grid_points(just_fits, 24.0, QTransform())) <= GRID_MAX_DOTS
    side = int(math.sqrt(GRID_MAX_DOTS))
    assert len(grid_points(QRectF(0, 0, 24.0 * (side - 2), 24.0 * (side - 2)), 24.0, QTransform())) > 0
    assert len(grid_points(QRectF(0, 0, 24.0 * (side + 2), 24.0 * (side + 2)), 24.0, QTransform())) == 0

@pytest.mark.parametrize("zoom", ZOOMS[::6])
def test_a_full_hd_window_never_needs_more_dots_than_the_limit(zoom):
    step, fade = grid_plan(zoom)
    area = QRectF(0, 0, 1920 / zoom, 1080 / zoom)
    total = len(grid_points(area, step, QTransform().scale(zoom, zoom)))
    if fade > 0:
        total += len(grid_points(area, step / 2, QTransform().scale(zoom, zoom), skip_coarse=True))
    assert 0 < total <= GRID_MAX_DOTS // 2

@pytest.mark.parametrize("name", ["light", "dark"])
def test_the_grid_color_is_a_quiet_gray_in_both_themes(name):
    colors = theme.LIGHT if name == "light" else theme.DARK
    grid = QColor(colors["map_grid"])
    assert abs(grid.red() - grid.green()) <= 6 and abs(grid.green() - grid.blue()) <= 6
    ratio = theme.contrast_ratio(colors["map_grid"], colors["background"])
    assert 1.3 <= ratio <= 2.4
    assert ratio < theme.contrast_ratio(colors["map_line"], colors["background"])
    assert ratio < theme.contrast_ratio(colors["border_strong"], colors["background"]) + 0.5

def test_the_dark_grid_is_lighter_than_its_background_and_the_light_one_darker():
    assert QColor(theme.DARK["map_grid"]).lightness() > QColor(theme.DARK["background"]).lightness()
    assert QColor(theme.LIGHT["map_grid"]).lightness() < QColor(theme.LIGHT["background"]).lightness()

@pytest.mark.parametrize("effects", [True, False])
def test_the_map_style_rule_is_a_single_flat_color(effects):
    for name in ("light", "dark"):
        theme.apply(name)
        qss = theme.stylesheet(effects=effects)
        rule = re.search(r"QGraphicsView#MapView \{([^}]*)\}", qss).group(1)
        assert "gradient" not in rule and "rgba" not in rule
        assert theme.PALETTE["background"] in rule

@pytest.mark.parametrize("fixture", ["setup", "flat_setup"])
@pytest.mark.parametrize("name", ["light", "dark"])
def test_the_background_is_one_flat_color_everywhere_except_the_dots(request, fixture, name):
    manager, view = request.getfixturevalue(fixture)
    theme.apply(name)
    QTest.qWait(40)
    image = image_of(view)
    expected = QColor(theme.PALETTE["background"])
    step = grid_plan(view.zoom)[0]
    scene_spots = [view.mapToScene(QPoint(x, y)) for x, y in ((12, 12), (440, 20), (880, 20), (30, 570), (880, 580))]
    for spot in scene_spots:
        ix, iy = math.floor(spot.x() / step), math.floor(spot.y() / step)
        middle = view.mapFromScene(QPointF((ix + 0.5) * step, (iy + 0.5) * step))
        assert image.pixelColor(middle) == expected

@pytest.mark.parametrize("name", ["light", "dark"])
def test_dots_are_drawn_in_the_grid_color_on_lattice_points(setup, name):
    manager, view = setup
    theme.apply(name)
    QTest.qWait(40)
    image = image_of(view)
    background = QColor(theme.PALETTE["background"])
    grid = QColor(theme.PALETTE["map_grid"])
    ix, iy, point = lattice_point(view, GRID_STEP)
    pixels = [image.pixelColor(point.x() + dx, point.y() + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
    strongest = max(pixels, key=lambda color: abs(color.lightness() - background.lightness()))
    assert strongest.name() == grid.name()

def test_the_dot_is_one_small_blob_not_a_line_or_a_cross(setup):
    manager, view = setup
    image = image_of(view)
    background = QColor(theme.PALETTE["background"])
    ix, iy, point = lattice_point(view, GRID_STEP)
    changed = [
        (dx, dy)
        for dx in range(-6, 7)
        for dy in range(-6, 7)
        if image.pixelColor(point.x() + dx, point.y() + dy) != background
    ]
    assert 5 <= len(changed) <= 9
    assert all(abs(dx) <= 1 and abs(dy) <= 1 for dx, dy in changed)

def test_the_dot_is_round_not_square(setup):
    manager, view = setup
    image = image_of(view)
    background = QColor(theme.PALETTE["background"])
    ix, iy, point = lattice_point(view, GRID_STEP)
    around = {
        (dx, dy): abs(image.pixelColor(point.x() + dx, point.y() + dy).lightness() - background.lightness())
        for dx in (-2, -1, 0, 1, 2)
        for dy in (-2, -1, 0, 1, 2)
    }
    center = max(around, key=around.get)
    full = around[center]
    cx, cy = center
    corners = [around[(cx + dx, cy + dy)] for dx in (-1, 1) for dy in (-1, 1) if (cx + dx, cy + dy) in around]
    sides = [around[(cx + dx, cy)] for dx in (-1, 1) if (cx + dx, cy) in around]
    assert full >= 40
    assert max(sides) >= 0.2 * full
    assert max(corners) <= 0.15 * full

def test_the_dots_move_with_the_map_when_panning(setup):
    manager, view = setup
    view.horizontalScrollBar().setValue(view.horizontalScrollBar().value() + 17)
    view.verticalScrollBar().setValue(view.verticalScrollBar().value() + 9)
    QTest.qWait(40)
    ix, iy, after = lattice_point(view, GRID_STEP)
    image = image_of(view)
    background = QColor(theme.PALETTE["background"])
    assert strongest_dot_delta(image, after, background) >= 10

def test_dots_follow_the_scene_after_zooming_in(setup):
    manager, view = setup
    set_zoom(view, 1.6)
    ix, iy, point = lattice_point(view, GRID_STEP)
    assert grid_plan(view.zoom) == (GRID_STEP, 0.0)
    delta = strongest_dot_delta(image_of(view), point, QColor(theme.PALETTE["background"]))
    assert delta >= 10

def test_zooming_out_keeps_a_grid_that_is_never_denser_than_the_minimum(setup):
    manager, view = setup
    set_zoom(view, MIN_ZOOM)
    step, fade = grid_plan(view.zoom)
    assert step == GRID_STEP * 4
    ix, iy, point = lattice_point(view, step)
    background = QColor(theme.PALETTE["background"])
    image = image_of(view)
    assert strongest_dot_delta(image, point, background) >= 10
    spacing = view.mapFromScene(QPointF(step, 0)).x() - view.mapFromScene(QPointF(0, 0)).x()
    assert spacing >= GRID_FULL - 1

def test_the_finer_level_is_drawn_fainter_than_the_main_one(setup):
    manager, view = setup
    zoom = 0.5 * GRID_FULL / GRID_STEP * 1.5
    set_zoom(view, zoom)
    step, fade = grid_plan(view.zoom)
    assert 0.2 < fade < 0.9
    half = step / 2
    scene = view.mapToScene(QPoint(60, 60))
    base_x, base_y = round(scene.x() / step) + 1, round(scene.y() / step) + 1
    coarse = lattice_dot_deltas(view, step, [(base_x, base_y)])[0]
    fine = lattice_dot_deltas(view, half, [(2 * base_x + 1, 2 * base_y + 1)])[0]
    assert coarse >= 10
    assert 0 < fine < coarse

@pytest.mark.parametrize("name", ["light", "dark"])
def test_main_dots_look_the_same_whatever_the_fade_of_the_finer_level(setup, monkeypatch, name):
    from guild.ui import map_view

    manager, view = setup
    theme.apply(name)
    background = QColor(theme.PALETTE["background"])
    monkeypatch.setattr(map_view, "grid_plan", lambda zoom: (2 * GRID_STEP, 0.0))
    plain = image_of(view)
    monkeypatch.setattr(map_view, "grid_plan", lambda zoom: (2 * GRID_STEP, 0.6))
    faded = image_of(view)
    ix, iy, point = lattice_point(view, 2 * GRID_STEP)
    for dx in (-2, -1, 0, 1, 2):
        for dy in (-2, -1, 0, 1, 2):
            spot = QPoint(point.x() + dx, point.y() + dy)
            assert plain.pixelColor(spot) == faded.pixelColor(spot)
    half = GRID_STEP
    fine = view.mapFromScene(QPointF((ix + 1) * 2 * GRID_STEP - half, iy * 2 * GRID_STEP - 2 * half))
    assert strongest_dot_delta(plain, fine, background) == 0
    assert strongest_dot_delta(faded, fine, background) >= 10

def test_the_finer_level_is_absent_when_the_zoom_hides_it(setup):
    manager, view = setup
    set_zoom(view, 0.25)
    step, fade = grid_plan(view.zoom)
    assert fade < 0.3
    scene = view.mapToScene(QPoint(60, 60))
    base_x, base_y = round(scene.x() / step) + 1, round(scene.y() / step) + 1
    half = step / 2
    coarse = lattice_dot_deltas(view, step, [(base_x, base_y)])[0]
    fine = lattice_dot_deltas(view, half, [(2 * base_x + 1, 2 * base_y + 1)])[0]
    assert fine < coarse

@pytest.mark.parametrize("fixture", ["setup", "flat_setup"])
def test_changing_the_theme_repaints_background_and_dots(request, fixture):
    manager, view = request.getfixturevalue(fixture)
    ix, iy, point = lattice_point(view, GRID_STEP)
    gap = view.mapFromScene(QPointF((ix + 0.5) * GRID_STEP, (iy + 0.5) * GRID_STEP))
    light = image_of(view)
    assert light.pixelColor(gap) == QColor(theme.LIGHT["background"])
    theme.apply("dark")
    QTest.qWait(40)
    dark = image_of(view)
    assert dark.pixelColor(gap) == QColor(theme.DARK["background"])
    delta = strongest_dot_delta(dark, point, QColor(theme.DARK["background"]))
    assert delta >= 8

def test_the_grid_looks_the_same_with_and_without_effects(app, monkeypatch):
    results = []
    for effects in (True, False):
        manager, view = build(app, monkeypatch, effects=effects)
        image = image_of(view)
        results.append([image.pixelColor(QPoint(x, y)) for x in (12, 36, 60, 84) for y in (12, 36, 60, 84)])
        view.close()
        manager.stack.close()
    assert results[0] == results[1]

def render_background(view, tiles):
    image = QImage(view.viewport().size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    for tile in tiles:
        painter.save()
        painter.setClipRect(tile)
        painter.setWorldTransform(view.viewportTransform())
        view.drawBackground(painter, view.mapToScene(tile).boundingRect())
        painter.restore()
    painter.end()
    return image

@pytest.mark.parametrize("zoom", [1.0, 1.6, 0.5, 0.25])
def test_painting_the_background_in_small_pieces_matches_painting_it_at_once(setup, zoom):
    manager, view = setup
    set_zoom(view, zoom)
    size = view.viewport().size()
    whole = render_background(view, [QRect(0, 0, size.width(), size.height())])
    pieces = [
        QRect(x, y, 17, 13).intersected(QRect(0, 0, size.width(), size.height()))
        for x in range(0, size.width(), 17)
        for y in range(0, size.height(), 13)
    ]
    assert render_background(view, pieces) == whole

def test_the_view_paints_its_whole_background_opaque(setup):
    manager, view = setup
    image = image_of(view)
    for x, y in ((0, 0), (899, 0), (0, 599), (899, 599)):
        assert image.pixelColor(x, y).alpha() == 255

def test_the_map_has_no_glass_gradient_from_top_to_bottom(setup):
    manager, view = setup
    image = image_of(view)
    expected = QColor(theme.PALETTE["background"])
    step = GRID_STEP
    column = view.mapToScene(QPoint(12, 0)).x()
    ix = math.floor(column / step)
    samples = set()
    for y in (12, 108, 204, 396, 492, 560):
        row = math.floor(view.mapToScene(QPoint(12, y)).y() / step)
        spot = view.mapFromScene(QPointF((ix + 0.5) * step, (row + 0.5) * step))
        samples.add(image.pixelColor(spot).name())
    assert samples == {expected.name()}

def test_nodes_are_not_snapped_to_the_grid(setup):
    manager, view = setup
    node_id = manager.graph.active_id
    view._on_item_moved(node_id, 13.7, 5.3)
    node = manager.graph.get(node_id)
    assert (node.x, node.y) == (13.7, 5.3)
    item = view.item_for(node_id)
    item.setPos(31.25, -7.5)
    item.moved.emit(node_id, 31.25, -7.5)
    node = manager.graph.get(node_id)
    assert (node.x, node.y) == (31.25, -7.5)

def test_there_is_no_grid_setting():
    from guild.core import settings

    assert not [name for name in dir(settings) if "grid" in name.lower()]
    assert not hasattr(settings.Settings, "grid")
