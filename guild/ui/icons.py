from __future__ import annotations
from functools import lru_cache
from weakref import WeakKeyDictionary
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QAbstractButton, QLabel
from shiboken6 import isValid
from guild.ui import theme
from guild.ui.theme import PALETTE

_PATHS = {
    "back": '<path d="M19 12H5"/><path d="M11 6l-6 6 6 6"/>',
    "forward": '<path d="M5 12h14"/><path d="M13 6l6 6-6 6"/>',
    "reload": '<path d="M19.5 12a7.5 7.5 0 1 1-2.3-5.4"/><path d="M19.5 4.5v4.5H15"/>',
    "stop": '<path d="M6.5 6.5l11 11"/><path d="M17.5 6.5l-11 11"/>',
    "star": '<path d="M12 3.8l2.5 5.2 5.7.8-4.1 4 1 5.7L12 16.8l-5.1 2.7 1-5.7-4.1-4 5.7-.8z"/>',
    "star_filled": '<path fill="currentColor" d="M12 3.8l2.5 5.2 5.7.8-4.1 4 1 5.7L12 16.8l-5.1 2.7 1-5.7-4.1-4 5.7-.8z"/>',
    "more": (
        '<circle cx="5.5" cy="12" r="1.5" fill="currentColor"/>'
        '<circle cx="12" cy="12" r="1.5" fill="currentColor"/>'
        '<circle cx="18.5" cy="12" r="1.5" fill="currentColor"/>'
    ),
    "minimize": '<path d="M6 12h12"/>',
    "maximize": '<rect x="6" y="6" width="12" height="12" rx="1.8"/>',
    "restore": (
        '<rect x="5" y="8.5" width="10.5" height="10.5" rx="1.8"/>'
        '<path d="M8.5 8.5V6.8A1.8 1.8 0 0 1 10.3 5H17.2A1.8 1.8 0 0 1 19 6.8V13.7A1.8 1.8 0 0 1 17.2 15.5H15.5"/>'
    ),
    "up": '<path d="M6 14.5l6-6 6 6"/>',
    "down": '<path d="M6 9.5l6 6 6-6"/>',
    "close": '<path d="M7 7l10 10"/><path d="M17 7L7 17"/>',
    "map": (
        '<rect x="2.5" y="9" width="6" height="6" rx="1.6"/>'
        '<rect x="15.5" y="3" width="6" height="6" rx="1.6"/>'
        '<rect x="15.5" y="15" width="6" height="6" rx="1.6"/>'
        '<path d="M8.5 12h3.5V6h3.5"/><path d="M12 12v6h3.5"/>'
    ),
    "private": (
        '<path d="M7 12.5l1.4-6a1.5 1.5 0 0 1 1.9-1.1l1.7.5 1.7-.5a1.5 1.5 0 0 1 1.9 1.1l1.4 6"/>'
        '<path d="M3.5 12.5h17"/>'
        '<circle cx="8" cy="17.2" r="2.4"/><circle cx="16" cy="17.2" r="2.4"/>'
        '<path d="M10.4 16.9a2 2 0 0 1 3.2 0"/>'
    ),
    "edit": '<path d="M4.5 19.5l1-4L16.2 4.8a2 2 0 0 1 2.9 0l.1.1a2 2 0 0 1 0 2.9L8.5 18.5z"/><path d="M14.5 6.5l3 3"/>',
    "save": (
        '<path d="M5.5 4.5h10.2l2.8 2.8v12.2h-13z"/><path d="M8.5 4.5v4.5h6V4.5"/>'
        '<path d="M8.5 19.5v-5.5h7v5.5"/>'
    ),
    "collection": '<path d="M12 4l8 4-8 4-8-4z"/><path d="M4 12l8 4 8-4"/><path d="M4 16l8 4 8-4"/>',
    "lock": '<rect x="5.5" y="10.5" width="13" height="9" rx="2.2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/>',
}

def _svg(name: str, color: str) -> bytes:
    body = _PATHS[name].replace("currentColor", color)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    ).encode()

def pixmap(name: str, color: str | None = None, size: int = 20) -> QPixmap:
    return _pixmap(name, color or PALETTE["icon"], size)

@lru_cache(maxsize=512)
def _pixmap(name: str, color: str, size: int) -> QPixmap:
    scale = 2
    pix = QPixmap(size * scale, size * scale)
    pix.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(QByteArray(_svg(name, color)))
    painter = QPainter(pix)
    renderer.render(painter)
    painter.end()
    pix.setDevicePixelRatio(scale)
    return pix

def icon(name: str, size: int = 20) -> QIcon:
    result = QIcon()
    result.addPixmap(pixmap(name, PALETTE["icon"], size), QIcon.Mode.Normal)
    result.addPixmap(pixmap(name, PALETTE["icon_disabled"], size), QIcon.Mode.Disabled)
    return result

def tinted_icon(name: str, color: str, size: int = 20) -> QIcon:
    result = QIcon()
    result.addPixmap(pixmap(name, color, size), QIcon.Mode.Normal)
    result.addPixmap(pixmap(name, PALETTE["icon_disabled"], size), QIcon.Mode.Disabled)
    return result

def _color(spec: str | None) -> str | None:
    if spec is None or spec.startswith("#"):
        return spec
    return PALETTE[spec]

_buttons: WeakKeyDictionary = WeakKeyDictionary()
_labels: WeakKeyDictionary = WeakKeyDictionary()

def bind(button: QAbstractButton, name: str, size: int = 20, color: str | None = None) -> None:
    _buttons[button] = (name, size, color)
    _apply_button(button, name, size, color)

def _apply_button(button: QAbstractButton, name: str, size: int, color: str | None) -> None:
    tint = _color(color)
    button.setIcon(icon(name, size) if tint is None else tinted_icon(name, tint, size))

def bind_label(label: QLabel, name: str, color: str, size: int = 20) -> None:
    _labels[label] = (name, color, size)
    label.setPixmap(pixmap(name, _color(color), size))

def unbind_label(label: QLabel) -> None:
    _labels.pop(label, None)

def refresh() -> None:
    for button, (name, size, color) in list(_buttons.items()):
        if isValid(button):
            _apply_button(button, name, size, color)
    for label, (name, color, size) in list(_labels.items()):
        if isValid(label):
            label.setPixmap(pixmap(name, _color(color), size))

theme.notifier.changed.connect(refresh)

NAMES = tuple(_PATHS)
