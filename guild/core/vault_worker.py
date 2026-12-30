from __future__ import annotations
import collections
import logging
import queue
import threading
from dataclasses import dataclass
from typing import Any, Callable
from PySide6.QtCore import QObject, Qt, Signal

logger = logging.getLogger("guild.logins")

@dataclass(frozen=True)
class Outcome:
    value: Any = None
    error: Exception | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

class VaultWorker(QObject):
    _ready = Signal()

    def __init__(self, vault, parent: QObject | None = None, threaded: bool = True):
        super().__init__(parent)
        self._vault = vault
        self._threaded = threaded
        self._jobs: queue.Queue = queue.Queue()
        self._done: collections.deque = collections.deque()
        self._thread: threading.Thread | None = None
        self.unavailable_noticed = False
        self._ready.connect(self._deliver, Qt.ConnectionType.QueuedConnection)

    @property
    def available(self) -> bool:
        return self._vault.available

    def read(self, origin: str, username: str, callback: Callable[[Outcome], None]) -> None:
        self._submit(self._vault.read, (origin, username), callback)

    def store(self, origin: str, username: str, password: str, callback: Callable[[Outcome], None]) -> None:
        self._submit(self._vault.store, (origin, username, password), callback)

    def delete(self, origin: str, username: str, callback: Callable[[Outcome], None]) -> None:
        self._submit(self._vault.delete, (origin, username), callback)

    def _submit(self, function, arguments: tuple, callback) -> None:
        self._jobs.put((function, arguments, callback))
        if self._threaded:
            self._start()
        else:
            self._work_once()

    def _start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="guild-vault", daemon=True)
            self._thread.start()

    def _loop(self) -> None:
        while self._work_once():
            pass

    def _work_once(self) -> bool:
        job = self._jobs.get() if self._threaded else self._jobs.get_nowait()
        if job is None:
            return False
        function, arguments, callback = job
        try:
            outcome = Outcome(value=function(*arguments))
        except Exception as error:
            logger.warning("O chaveiro falhou: %s", error)
            outcome = Outcome(error=error)
        self._done.append((callback, outcome))
        self._ready.emit()
        return True

    def _deliver(self) -> None:
        while self._done:
            callback, outcome = self._done.popleft()
            callback(outcome)

    def shutdown(self) -> None:
        if self._thread is not None:
            self._jobs.put(None)
