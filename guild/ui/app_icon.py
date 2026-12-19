from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QIcon, QPainter, QPixmap

from guild.utils.constants import ICON_FILE_NAME

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
ICON_PATH = ASSETS_DIR / ICON_FILE_NAME
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
CORNER_RADIUS_RATIO = 0.225

def load_source(path: Path | str = ICON_PATH) -> QPixmap | None:
    pixmap = QPixmap(str(path))
    if pixmap.isNull():
        return None
    return pixmap

def rounded_pixmap(source: QPixmap, size: int, radius_ratio: float = CORNER_RADIUS_RATIO) -> QPixmap:
    side = min(source.width(), source.height())
    square = source.copy((source.width() - side) // 2, (source.height() - side) // 2, side, side)
    scaled = square.scaled(size, size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    result = QPixmap(size, size)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(scaled))
    radius = size * radius_ratio
    painter.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)
    painter.end()
    return result

def app_icon(path: Path | str = ICON_PATH) -> QIcon | None:
    source = load_source(path)
    if source is None:
        return None
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(rounded_pixmap(source, size))
    return icon
