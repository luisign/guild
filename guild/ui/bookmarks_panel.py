from __future__ import annotations
from guild.i18n import tr
from guild.ui.list_panel import ListPanel, PanelRow

class BookmarksPanel(ListPanel):
    @property
    def heading(self) -> str:
        return tr("bookmarks.heading")

    @property
    def search_hint(self) -> str:
        return tr("bookmarks.search")

    @property
    def empty_message(self) -> str:
        return tr("bookmarks.empty")

    def fetch(self, query: str) -> list[PanelRow]:
        return [
            PanelRow(bookmark.url, bookmark.title or bookmark.url, bookmark.url, bookmark.url)
            for bookmark in self._storage.bookmarks(query=query)
        ]

    def delete(self, row: PanelRow) -> None:
        self._storage.remove_bookmark(row.key)
