from __future__ import annotations
from dataclasses import dataclass
from PySide6.QtCore import QObject, Signal
from guild.core.map_collections import comparable_url
from guild.utils.constants import BLANK_URL

@dataclass(frozen=True)
class Origin:
    id: int
    name: str

def _entry(node, url: str | None = None) -> tuple:
    return (node.parent_id, round(node.x), round(node.y), comparable_url(node.url if url is None else url))

class MapTracker(QObject):
    changed = Signal()

    def __init__(self, manager, parent: QObject | None = None):
        super().__init__(parent)
        self._manager = manager
        self._origin: Origin | None = None
        self._baseline: dict[int, tuple] = {}
        self._settling: dict[int, str] = {}
        self._unsaved = False
        for signal in (manager.page_opened, manager.node_changed, manager.node_moved):
            signal.connect(self._on_change)
        manager.page_closed.connect(self._on_closed)
        manager.load_finished.connect(self._on_load_finished)

    @property
    def origin(self) -> Origin | None:
        return self._origin

    @property
    def unsaved(self) -> bool:
        return self._unsaved

    def _current(self) -> dict[int, tuple]:
        return {n.id: _entry(n, self._settling.get(n.id)) for n in self._manager.graph.nodes()}

    def _compute(self) -> bool:
        if self._origin is None:
            nodes = self._manager.graph.nodes()
            return len(nodes) > 1 or any(comparable_url(n.url) not in ("", BLANK_URL) for n in nodes)
        return self._current() != self._baseline

    def _refresh(self, force: bool = False) -> None:
        unsaved = self._compute()
        if unsaved != self._unsaved or force:
            self._unsaved = unsaved
            self.changed.emit()

    def mark_saved(self, origin: Origin) -> None:
        self._origin = origin
        self._settling = {}
        self._baseline = self._current()
        self._refresh(force=True)

    def mark_opened(self, origin: Origin) -> None:
        self._origin = origin
        self._settling = {n.id: n.url for n in self._manager.graph.nodes()}
        self._baseline = self._current()
        self._refresh(force=True)

    def forget_origin(self) -> None:
        self._origin = None
        self._baseline = {}
        self._settling = {}
        self._refresh(force=True)

    def rename_origin(self, name: str) -> None:
        if self._origin is not None and self._origin.name != name:
            self._origin = Origin(self._origin.id, name)
            self.changed.emit()

    def _on_change(self, *_args) -> None:
        self._refresh()

    def _on_closed(self, node_id: int) -> None:
        self._settling.pop(node_id, None)
        self._refresh()

    def _on_load_finished(self, node_id: int, _ok: bool) -> None:
        if node_id not in self._settling:
            return
        del self._settling[node_id]
        if self._origin is not None and node_id in self._baseline and node_id in self._manager.graph:
            parent, x, y, _url = self._baseline[node_id]
            self._baseline[node_id] = (parent, x, y, comparable_url(self._manager.graph.get(node_id).url))
        self._refresh()
