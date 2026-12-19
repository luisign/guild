from __future__ import annotations

import logging
import sqlite3

from PySide6.QtCore import QObject, QTimer

from guild.core.session import snapshot_of

logger = logging.getLogger("guild.session")

SAVE_DELAY_MS = 2000

class SessionRecorder(QObject):
    def __init__(self, manager, storage, delay_ms: int = SAVE_DELAY_MS, parent: QObject | None = None):
        super().__init__(parent)
        self._manager = manager
        self._storage = storage
        self._dirty = False
        self._active = True
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(delay_ms)
        self._timer.timeout.connect(self.save_now)
        self._signals = (
            manager.page_opened,
            manager.page_closed,
            manager.active_changed,
            manager.node_changed,
            manager.node_moved,
        )
        for signal in self._signals:
            signal.connect(self._on_change)

    @property
    def dirty(self) -> bool:
        return self._dirty

    @property
    def active(self) -> bool:
        return self._active

    def _on_change(self, *_args) -> None:
        self.touch()

    def touch(self) -> None:
        if not self._active:
            return
        self._dirty = True
        if not self._timer.isActive():
            self._timer.start()

    def save_now(self) -> None:
        self._timer.stop()
        if not self._active:
            return
        try:
            self._storage.save_session(snapshot_of(self._manager.graph))
        except sqlite3.Error as error:
            logger.warning("Não foi possível gravar a sessão: %s", error)
            return
        self._dirty = False

    def flush(self) -> None:
        if self._active and self._dirty:
            self.save_now()

    def stop(self) -> None:
        self.flush()
        self._active = False
        self._timer.stop()
        for signal in self._signals:
            try:
                signal.disconnect(self._on_change)
            except (RuntimeError, TypeError):
                pass
