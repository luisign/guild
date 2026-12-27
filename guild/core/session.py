from __future__ import annotations

import math
from dataclasses import dataclass
from urllib.parse import urlsplit

from guild.core.navigation_graph import NavigationGraph
from guild.utils.constants import BLANK_URL, VIEW_SOURCE_PREFIX

RESTORABLE_SCHEMES = ("http", "https", "file")

@dataclass(frozen=True)
class SessionPage:
    page_id: int
    parent_id: int | None
    url: str
    title: str
    x: float
    y: float
    order: int

@dataclass(frozen=True)
class SessionSnapshot:
    pages: tuple[SessionPage, ...]
    active_id: int | None

def snapshot_of(graph: NavigationGraph) -> SessionSnapshot:
    pages = tuple(
        SessionPage(n.id, n.parent_id, n.url, n.title, n.x, n.y, n.order) for n in graph.nodes()
    )
    return SessionSnapshot(pages, graph.active_id)

def safe_url(url: str) -> str:
    if not isinstance(url, str):
        return BLANK_URL
    if url == BLANK_URL:
        return url
    target = url[len(VIEW_SOURCE_PREFIX):] if url.lower().startswith(VIEW_SOURCE_PREFIX) else url
    try:
        scheme = urlsplit(target).scheme.lower()
    except ValueError:
        return BLANK_URL
    return url if scheme in RESTORABLE_SCHEMES else BLANK_URL

def finite(value: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) else 0.0

def _has_cycle(start: int, parents: dict[int, int | None]) -> bool:
    seen: set[int] = set()
    current: int | None = start
    while current is not None:
        if current in seen:
            return True
        seen.add(current)
        current = parents.get(current)
    return False

def cleaned(pages: list[SessionPage], active_id: int | None) -> SessionSnapshot | None:
    unique: dict[int, SessionPage] = {}
    for page in sorted(pages, key=lambda p: (p.order, p.page_id)):
        unique.setdefault(page.page_id, page)
    if not unique:
        return None

    parents = {
        page_id: (page.parent_id if page.parent_id in unique else None)
        for page_id, page in unique.items()
    }
    for page_id in unique:
        if _has_cycle(page_id, parents):
            parents[page_id] = None

    result = tuple(
        SessionPage(
            page_id=page.page_id,
            parent_id=parents[page.page_id],
            url=safe_url(page.url),
            title=page.title if isinstance(page.title, str) else "",
            x=finite(page.x),
            y=finite(page.y),
            order=page.order,
        )
        for page in unique.values()
    )
    active = active_id if active_id in unique else min(unique, key=lambda i: unique[i].order)
    return SessionSnapshot(result, active)
