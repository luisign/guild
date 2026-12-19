from __future__ import annotations

from guild.ui.list_panel import ListPanel, PanelRow

class BookmarksPanel(ListPanel):
    heading = "Favoritos"
    search_hint = "Pesquisar nos favoritos"
    empty_message = "Nenhum favorito ainda. Use a estrela na barra de endereço ou Ctrl+D."

    def fetch(self, query: str) -> list[PanelRow]:
        return [
            PanelRow(bookmark.url, bookmark.title or bookmark.url, bookmark.url, bookmark.url)
            for bookmark in self._storage.bookmarks(query=query)
        ]

    def delete(self, row: PanelRow) -> None:
        self._storage.remove_bookmark(row.key)
