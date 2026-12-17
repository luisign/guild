import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QWidget

from guild.ui.backdrop import BackdropBlur, blur_enabled, blur_image
from guild.ui.glass import GlassFrame
from guild.ui.main_window import MainWindow
from tests.helpers import show_and_settle

def _stripes(width=120, height=60) -> QImage:
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    for x in range(0, width, 4):
        painter.fillRect(x, 0, 2, height, QColor("black"))
    painter.end()
    return image

def _contrast(image: QImage) -> int:
    values = [image.pixelColor(x, 10).red() for x in range(image.width())]
    return max(values) - min(values)

def test_blur_keeps_size_and_softens_detail(app):
    original = _stripes()
    small, blurred = blur_image(original)
    assert blurred.size() == original.size()
    assert _contrast(original) > 200
    assert _contrast(blurred) < 80

@pytest.mark.parametrize("flag, no_effects, expected", [("1", "", True), ("", "", False), ("1", "1", False), ("0", "", False)])
def test_blur_enabled_flag(monkeypatch, flag, no_effects, expected):
    monkeypatch.setenv("GUILD_BLUR", flag)
    monkeypatch.setenv("GUILD_NO_EFFECTS", no_effects)
    assert blur_enabled() is expected

def _scene(app):
    parent = QWidget()
    parent.resize(300, 200)
    source = QWidget(parent)
    source.setGeometry(0, 40, 300, 160)
    source.setStyleSheet("background: #ffcc00;")
    glass = GlassFrame(parent)
    glass.setGeometry(100, 60, 120, 40)
    parent.show()
    return parent, source, glass

def test_region_is_clipped_to_the_source(app):
    parent, source, glass = _scene(app)
    blur = BackdropBlur(glass, source)
    inner = glass.contentsRect()
    expected = QRect(100 + inner.left(), 60 + inner.top() - 40, inner.width(), inner.height())
    assert blur.region() == expected.intersected(source.rect())
    glass.setGeometry(100, 20, 120, 40)
    region = blur.region()
    assert not region.isEmpty() and source.rect().contains(region)
    glass.setGeometry(100, 0, 120, 30)
    assert blur.region().isEmpty()

def test_identical_frames_are_skipped(app):
    parent, source, glass = _scene(app)
    blur = BackdropBlur(glass, source)
    blur._tick()
    assert blur.stats.repaints == 1 and blur.image is not None
    blur._timer.stop()
    blur._tick()
    assert blur.stats.repaints == 1 and blur.stats.skipped == 1
    blur._timer.stop()

def test_kick_forces_a_new_capture(app):
    parent, source, glass = _scene(app)
    blur = BackdropBlur(glass, source)
    blur._tick()
    blur._timer.stop()
    blur.kick()
    assert blur.stats.repaints == 2
    blur.stop()

def test_hidden_glass_does_not_capture(app):
    parent, source, glass = _scene(app)
    glass.hide()
    blur = BackdropBlur(glass, source)
    blur._tick()
    assert blur.stats.ticks == 0 and blur.image is None

def test_find_bar_has_no_backdrop_by_default(app, monkeypatch):
    monkeypatch.delenv("GUILD_BLUR", raising=False)
    win = MainWindow()
    show_and_settle(win)
    try:
        assert win.find_bar.backdrop is None
    finally:
        win.close()

def test_find_bar_gets_backdrop_when_enabled(app, monkeypatch):
    monkeypatch.setenv("GUILD_BLUR", "1")
    win = MainWindow()
    show_and_settle(win)
    try:
        assert win.find_bar.backdrop is not None
        win.open_find_bar()
        assert win.find_bar.backdrop.stats.ticks >= 1
        win.find_bar.close_bar()
    finally:
        win.close()
