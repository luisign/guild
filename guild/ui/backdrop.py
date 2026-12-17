from __future__ import annotations

import os
import time

from PySide6.QtCore import QObject, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QWidget

FAST_MS = 80
SLOW_MS = 500
DOWNSCALE = 6

def blur_enabled() -> bool:
    from guild.ui.theme import effects_enabled

    flag = os.environ.get("GUILD_BLUR", "").strip().lower() in {"1", "true", "yes", "sim"}
    return flag and effects_enabled()

def blur_image(image: QImage, factor: int = DOWNSCALE) -> tuple[QImage, QImage]:
    w, h = max(1, image.width()), max(1, image.height())
    small = image.scaled(
        QSize(max(1, w // factor), max(1, h // factor)),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )

    tiny = small.scaled(
        QSize(max(1, small.width() // 2), max(1, small.height() // 2)),
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    blurred = tiny.scaled(QSize(w, h), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return small, blurred

class Stats:

    def __init__(self):
        self.ticks = 0
        self.skipped = 0
        self.repaints = 0
        self.grab_ms: list[float] = []
        self.blur_ms: list[float] = []

    def summary(self) -> dict:
        def avg(values):
            return sum(values) / len(values) if values else 0.0

        return {
            "ticks": self.ticks,
            "ignorados_sem_mudanca": self.skipped,
            "repintados": self.repaints,
            "captura_ms_media": round(avg(self.grab_ms), 2),
            "captura_ms_max": round(max(self.grab_ms, default=0.0), 2),
            "blur_ms_media": round(avg(self.blur_ms), 2),
            "blur_ms_max": round(max(self.blur_ms, default=0.0), 2),
        }

class BackdropBlur(QObject):
    updated = Signal()

    def __init__(self, glass: QWidget, source: QWidget):
        super().__init__(glass)
        self._glass = glass
        self._source = source
        self.image: QImage | None = None
        self.stats = Stats()
        self._last_small: QImage | None = None
        self._interval = FAST_MS
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._tick)

    def start(self) -> None:
        self.kick()

    def stop(self) -> None:
        self._timer.stop()

    def kick(self) -> None:
        self._interval = FAST_MS
        self._last_small = None
        self._timer.stop()
        self._tick()

    def region(self) -> QRect:
        body = self._glass.contentsRect().translated(self._glass.pos())
        rect = body.translated(-self._source.pos())
        return rect.intersected(self._source.rect())

    def _tick(self) -> None:
        if not self._glass.isVisible():
            return
        self.stats.ticks += 1
        rect = self.region()
        if rect.isEmpty():
            self._schedule(changed=False)
            return

        t0 = time.perf_counter()
        grabbed = self._source.grab(rect).toImage()
        t1 = time.perf_counter()
        self.stats.grab_ms.append((t1 - t0) * 1000)

        small, blurred = blur_image(grabbed)
        if self._last_small is not None and small == self._last_small:
            self.stats.skipped += 1
            self._schedule(changed=False)
            return
        t2 = time.perf_counter()
        self.stats.blur_ms.append((t2 - t1) * 1000)

        self._last_small = small
        self.image = blurred
        self.stats.repaints += 1
        self.updated.emit()
        self._schedule(changed=True)

    def _schedule(self, changed: bool) -> None:
        self._interval = FAST_MS if changed else min(SLOW_MS, int(self._interval * 1.6))
        self._timer.start(self._interval)
