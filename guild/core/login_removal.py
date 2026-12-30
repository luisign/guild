from __future__ import annotations
import logging
import sqlite3
from functools import partial
from typing import Callable
from guild.core.vault_worker import Outcome, VaultWorker

logger = logging.getLogger("guild.logins")

Entry = tuple[str, str]

class _Removal:
    def __init__(self, storage, worker: VaultWorker, entries: list[Entry], done: Callable[[list[Entry]], None]):
        self._storage = storage
        self._worker = worker
        self._entries = entries
        self._done = done
        self._pending = len(entries)
        self._failed: list[Entry] = []

    def start(self) -> None:
        if not self._entries:
            self._done([])
            return
        for entry in self._entries:
            self._worker.delete(entry[0], entry[1], partial(self._deleted, entry))

    def _deleted(self, entry: Entry, outcome: Outcome) -> None:
        if outcome.ok:
            try:
                self._storage.delete_login(entry[0], entry[1])
            except sqlite3.Error as error:
                logger.warning("Não foi possível esquecer o login: %s", error)
                self._failed.append(entry)
        else:
            self._failed.append(entry)
        self._pending -= 1
        if self._pending == 0:
            self._done(self._failed)

def remove_logins(storage, worker: VaultWorker, entries: list[Entry], done: Callable[[list[Entry]], None]) -> None:
    _Removal(storage, worker, list(dict.fromkeys(entries)), done).start()
