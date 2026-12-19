import sys

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap

from guild.ui import app_icon
from guild.ui.app_identity import apply_identity
from guild.utils.constants import DESKTOP_ID
from guild.utils.process_name import set_process_name

RED = QColor(200, 30, 30)
BLUE = QColor(30, 60, 200)

def make_source(tmp_path, width=400, height=400, name="guild_icon.png"):
    pixmap = QPixmap(width, height)
    pixmap.fill(RED)
    painter = QPainter(pixmap)
    painter.fillRect(width // 2 - 30, height // 2 - 30, 60, 60, BLUE)
    painter.end()
    path = tmp_path / name
    assert pixmap.save(str(path), "PNG")
    return path

def pixel(pixmap, x, y):
    return pixmap.toImage().pixelColor(x, y)

@pytest.fixture
def source(app, tmp_path):
    return app_icon.load_source(make_source(tmp_path))

def test_corners_are_transparent_and_the_body_is_opaque(source):
    result = app_icon.rounded_pixmap(source, 256)
    assert result.width() == result.height() == 256
    for x, y in [(0, 0), (255, 0), (0, 255), (255, 255), (3, 3), (10, 10)]:
        assert pixel(result, x, y).alpha() == 0, (x, y)
    for x, y in [(128, 1), (1, 128), (254, 128), (128, 254), (24, 24), (231, 24), (24, 231), (231, 231)]:
        assert pixel(result, x, y).alpha() == 255, (x, y)

def test_the_center_keeps_the_original_colors(source):
    result = app_icon.rounded_pixmap(source, 128)
    assert pixel(result, 64, 64).rgb() == BLUE.rgb()
    assert pixel(result, 20, 64).rgb() == RED.rgb()

def test_corner_radius_follows_the_ratio(source):
    small = app_icon.rounded_pixmap(source, 256, 0.1)
    large = app_icon.rounded_pixmap(source, 256, 0.4)
    assert pixel(small, 12, 12).alpha() == 255
    assert pixel(large, 12, 12).alpha() == 0
    assert pixel(large, 25, 25).alpha() == 0
    assert pixel(large, 40, 40).alpha() == 255

def test_zero_radius_keeps_square_corners(source):
    square = app_icon.rounded_pixmap(source, 64, 0.0)
    assert pixel(square, 0, 0).alpha() == 255 and pixel(square, 63, 63).alpha() == 255

def test_edges_are_antialiased(source):
    result = app_icon.rounded_pixmap(source, 256)
    alphas = {pixel(result, i, i).alpha() for i in range(0, 30)}
    assert any(0 < value < 255 for value in alphas)

def test_non_square_images_are_cropped_not_stretched(app, tmp_path):
    wide = app_icon.load_source(make_source(tmp_path, 600, 300, "wide.png"))
    result = app_icon.rounded_pixmap(wide, 100)
    assert result.width() == result.height() == 100
    assert pixel(result, 50, 50).rgb() == BLUE.rgb()
    assert pixel(result, 42, 50).rgb() == BLUE.rgb()
    assert pixel(result, 50, 42).rgb() == BLUE.rgb()
    tall = app_icon.load_source(make_source(tmp_path, 300, 600, "tall.png"))
    result = app_icon.rounded_pixmap(tall, 100)
    assert pixel(result, 50, 50).rgb() == BLUE.rgb()
    assert pixel(result, 42, 50).rgb() == BLUE.rgb()
    assert pixel(result, 50, 42).rgb() == BLUE.rgb()

def test_app_icon_has_every_size_and_is_rounded_in_each(app, tmp_path):
    icon = app_icon.app_icon(make_source(tmp_path))
    assert isinstance(icon, QIcon) and not icon.isNull()
    sizes = {size.width() for size in icon.availableSizes()}
    assert sizes == {16, 24, 32, 48, 64, 128, 256, 512}
    for size in sizes:
        pixmap = icon.pixmap(size)
        assert pixel(pixmap, 0, 0).alpha() == 0
        assert pixel(pixmap, size // 2, size // 2).alpha() == 255

def test_missing_file_returns_none(app, tmp_path):
    assert app_icon.load_source(tmp_path / "nao_existe.png") is None
    assert app_icon.app_icon(tmp_path / "nao_existe.png") is None

def test_corrupt_file_returns_none(app, tmp_path):
    broken = tmp_path / "quebrado.png"
    broken.write_bytes(b"isto nao e uma imagem")
    assert app_icon.app_icon(broken) is None

def test_default_icon_path_is_inside_the_package_assets():
    assert app_icon.ICON_PATH.name == "guild_icon.png"
    assert app_icon.ICON_PATH.parent.name == "assets"
    assert app_icon.ICON_PATH.parent.parent.name == "guild"

@pytest.fixture
def clean_identity(app):
    desktop = QGuiApplication.desktopFileName()
    icon = QGuiApplication.windowIcon()
    yield
    QGuiApplication.setDesktopFileName(desktop)
    QGuiApplication.setWindowIcon(icon)

def test_apply_identity_sets_desktop_id_and_window_icon(app, tmp_path, clean_identity):
    assert apply_identity(app, make_source(tmp_path)) is True
    assert app.desktopFileName() == DESKTOP_ID == "guild"
    assert not app.windowIcon().isNull()
    assert pixel(app.windowIcon().pixmap(64), 0, 0).alpha() == 0

def test_apply_identity_without_icon_still_sets_the_desktop_id(app, tmp_path, clean_identity):
    QGuiApplication.setWindowIcon(QIcon())
    assert apply_identity(app, tmp_path / "nao_existe.png") is False
    assert app.desktopFileName() == "guild"
    assert app.windowIcon().isNull()

@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="nome do processo só em Linux")
def test_process_name_is_changed_and_truncated_to_the_kernel_limit():
    comm = open("/proc/self/comm").read().strip()
    try:
        assert set_process_name("Guild") is True
        assert open("/proc/self/comm").read().strip() == "Guild"
        assert set_process_name("nome-muito-comprido-demais") is True
        assert open("/proc/self/comm").read().strip() == "nome-muito-comp"
    finally:
        set_process_name(comm)
