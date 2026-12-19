from __future__ import annotations

import logging
import sqlite3

from PySide6.QtCore import QObject

from guild.utils.url_utils import is_saveable_url

logger = logging.getLogger("guild.history")

class HistoryRecorder(QObject):
    def __init__(self, manager, storage, parent: QObject | None = None):
        super().__init__(parent)
        self._manager = manager
        self._storage = storage
        self._last_url: dict[int, str] = {}
        self._visit_id: dict[int, int | None] = {}
        manager.load_finished.connect(self._on_load_finished)
        manager.title_changed.connect(self._on_title_changed)
        manager.page_closed.connect(self._forget)

    def _forget(self, node_id: int) -> None:
        self._last_url.pop(node_id, None)
        self._visit_id.pop(node_id, None)

    def _on_load_finished(self, node_id: int, ok: bool) -> None:
        restored = self._manager.take_restored_url(node_id)
        if not ok:
            return
        page = self._manager.page_of(node_id)
        if page.error_kind is not None:
            return
        url = page.url().toString()
        if not is_saveable_url(url):
            self._forget(node_id)
            return
        if restored is not None:
            self._last_url[node_id] = url
            self._visit_id[node_id] = None
            return
        if url == self._last_url.get(node_id):
            return
        self._last_url[node_id] = url
        self._visit_id[node_id] = self._add(url, self._manager.graph.get(node_id).title)

    def _add(self, url: str, title: str) -> int | None:
        try:
            return self._storage.add_visit(url, title)
        except sqlite3.Error as error:
            logger.warning("Não foi possível registrar a visita: %s", error)
            return None

    def _on_title_changed(self, node_id: int, _title: str) -> None:
        visit_id = self._visit_id.get(node_id)
        if not visit_id or node_id not in self._manager.graph:
            return
        if self._manager.is_loading(node_id):
            return
        if self._manager.page_of(node_id).url().toString() != self._last_url.get(node_id):
            return
        title = self._manager.graph.get(node_id).title
        if not title:
            return
        try:
            self._storage.update_visit_title(visit_id, title)
        except sqlite3.Error as error:
            logger.warning("Não foi possível atualizar o título da visita: %s", error)
