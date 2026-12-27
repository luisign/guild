from __future__ import annotations
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from guild.core import map_layout
from guild.i18n import tr
from guild.utils.constants import BLANK_URL, VIEW_SOURCE_PREFIX

def domain_of(url: str) -> str:
    if url.lower().startswith(VIEW_SOURCE_PREFIX):
        return domain_of(url[len(VIEW_SOURCE_PREFIX):])
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https"):
        return ""
    host = (parts.hostname or "").lower()
    return host[4:] if host.startswith("www.") else host

@dataclass
class PageNode:
    id: int
    parent_id: int | None
    order: int
    title: str = ""
    url: str = BLANK_URL
    x: float = 0.0
    y: float = 0.0
    unseen: bool = False

    @property
    def domain(self) -> str:
        return domain_of(self.url)

    @property
    def is_source(self) -> bool:
        return self.url.lower().startswith(VIEW_SOURCE_PREFIX)

    @property
    def display_title(self) -> str:
        title = self.title.strip() or self.domain or tr("page.default_title")
        return tr("page.source_title", title=title) if self.is_source else title

@dataclass(frozen=True)
class CloseResult:
    closed_id: int
    active_id: int
    new_page: PageNode | None
    reparented: tuple[int, ...] = field(default_factory=tuple)

class NavigationGraph:
    def __init__(self) -> None:
        self._nodes: dict[int, PageNode] = {}
        self._recent: list[int] = []
        self._active_id: int | None = None
        self._next_id = 1

    def __len__(self) -> int:
        return len(self._nodes)

    def __contains__(self, node_id: object) -> bool:
        return node_id in self._nodes

    def get(self, node_id: int) -> PageNode:
        try:
            return self._nodes[node_id]
        except KeyError:
            raise KeyError(f"Página inexistente: {node_id}") from None

    def nodes(self) -> list[PageNode]:
        return sorted(self._nodes.values(), key=lambda n: n.order)

    def roots(self) -> list[PageNode]:
        return [n for n in self.nodes() if n.parent_id is None]

    def children(self, node_id: int) -> list[PageNode]:
        self.get(node_id)
        return [n for n in self.nodes() if n.parent_id == node_id]

    def parent(self, node_id: int) -> PageNode | None:
        parent_id = self.get(node_id).parent_id
        return None if parent_id is None else self._nodes[parent_id]

    @property
    def active_id(self) -> int | None:
        return self._active_id

    @property
    def active(self) -> PageNode | None:
        return None if self._active_id is None else self._nodes[self._active_id]

    @property
    def next_id(self) -> int:
        return self._next_id

    @property
    def recent_ids(self) -> list[int]:
        return list(self._recent)

    @property
    def has_unseen(self) -> bool:
        return any(n.unseen for n in self._nodes.values())

    def create(
        self,
        parent_id: int | None = None,
        url: str = BLANK_URL,
        title: str = "",
        activate: bool = True,
        position: tuple[float, float] | None = None,
    ) -> PageNode:
        occupied = [(n.x, n.y) for n in self._nodes.values()]
        if parent_id is not None:
            parent = self.get(parent_id)
            if position is None:
                position = map_layout.position_for_child((parent.x, parent.y), occupied)
        elif position is None:
            position = map_layout.position_for_root(occupied)

        node = PageNode(
            id=self._next_id,
            parent_id=parent_id,
            order=self._next_id,
            title=title,
            url=url,
            x=position[0],
            y=position[1],
        )
        self._next_id += 1
        self._nodes[node.id] = node

        if activate or self._active_id is None:
            self._recent.insert(0, node.id)
            self._active_id = node.id
        else:
            node.unseen = True
            self._recent.append(node.id)
        return node

    def reset(self) -> None:
        self._nodes = {}
        self._recent = []
        self._active_id = None

    def restore(self, pages, active_id: int) -> list[PageNode]:
        if self._nodes:
            raise RuntimeError("O grafo já tem páginas")
        restored = [
            PageNode(
                id=page.page_id,
                parent_id=page.parent_id,
                order=page.order,
                title=page.title,
                url=page.url,
                x=page.x,
                y=page.y,
            )
            for page in sorted(pages, key=lambda p: p.order)
        ]
        self._nodes = {node.id: node for node in restored}
        if active_id not in self._nodes:
            raise KeyError(f"Página inexistente: {active_id}")
        self._next_id = max(max(n.id for n in restored), max(n.order for n in restored)) + 1
        others = sorted((n.id for n in restored if n.id != active_id), key=lambda i: self._nodes[i].order, reverse=True)
        self._recent = [active_id, *others]
        self._active_id = active_id
        return restored

    def activate(self, node_id: int) -> PageNode:
        node = self.get(node_id)
        node.unseen = False
        self._recent.remove(node_id)
        self._recent.insert(0, node_id)
        self._active_id = node_id
        return node

    def update(self, node_id: int, title: str | None = None, url: str | None = None) -> PageNode:
        node = self.get(node_id)
        if title is not None:
            node.title = title
        if url is not None:
            node.url = url
        return node

    def move(self, node_id: int, x: float, y: float) -> PageNode:
        node = self.get(node_id)
        node.x, node.y = x, y
        return node

    def mark_all_seen(self) -> None:
        for node in self._nodes.values():
            node.unseen = False

    def close(self, node_id: int) -> CloseResult:
        node = self.get(node_id)
        was_active = node_id == self._active_id
        parent_id = node.parent_id

        reparented = tuple(child.id for child in self.children(node_id))
        for child_id in reparented:
            self._nodes[child_id].parent_id = parent_id

        del self._nodes[node_id]
        self._recent.remove(node_id)

        new_page: PageNode | None = None
        if was_active:
            if parent_id is not None:
                self.activate(parent_id)
            elif self._recent:
                self.activate(self._recent[0])
            else:
                new_page = self.create()
        assert self._active_id is not None
        return CloseResult(node_id, self._active_id, new_page, reparented)

    def neighbor_by_creation(self, step: int) -> int | None:
        ordered = self.nodes()
        if not ordered or self._active_id is None:
            return None
        index = next(i for i, n in enumerate(ordered) if n.id == self._active_id)
        return ordered[(index + step) % len(ordered)].id
