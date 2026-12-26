from __future__ import annotations
from PySide6.QtCore import QTimer, Qt, Signal
from guild.i18n import tr
from guild.ui.list_panel import ListPanel, PanelRow
from guild.utils.time_format import format_visit_time

CONFIRM_TIMEOUT_MS = 4000

def pages_label(count: int) -> str:
    return tr("collections.page_one") if count == 1 else tr("collections.page_other", count=count)

class CollectionsPanel(ListPanel):
    collection_chosen = Signal(int)
    rename_requested = Signal(int)

    @property
    def heading(self) -> str:
        return tr("collections.heading")

    @property
    def empty_message(self) -> str:
        return tr("collections.empty")

    def __init__(self, storage, parent=None, unavailable_message: str | None = None):
        self._confirming_key: int | None = None
        super().__init__(storage, parent, unavailable_message)
        self.search.hide()
        self.list.delegate.edit_enabled = True
        self.confirm_timer = QTimer(self)
        self.confirm_timer.setSingleShot(True)
        self.confirm_timer.setInterval(CONFIRM_TIMEOUT_MS)
        self.confirm_timer.timeout.connect(self._expire_confirmation)

    @property
    def confirming_key(self) -> int | None:
        return self._confirming_key

    def fetch(self, query: str) -> list[PanelRow]:
        rows = []
        for collection in self._storage.collections():
            confirming = collection.id == self._confirming_key
            subtitle = tr("collections.confirm_delete") if confirming else pages_label(collection.page_count)
            rows.append(
                PanelRow(collection.id, collection.name, subtitle, collection.name, format_visit_time(collection.saved_at))
            )
        return rows

    def delete(self, row: PanelRow) -> None:
        self._storage.delete_collection(row.key)

    def edit(self, row: PanelRow) -> None:
        self.rename_requested.emit(row.key)

    def open_panel(self) -> None:
        super().open_panel()
        if self._rows:
            self.list.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _focus_search(self) -> None:
        return None

    def _on_open_row(self, index: int, new_page: bool) -> None:
        if 0 <= index < len(self._rows):
            self.collection_chosen.emit(self._rows[index].key)

    def _on_remove_row(self, index: int) -> None:
        if not 0 <= index < len(self._rows):
            return
        key = self._rows[index].key
        if key != self._confirming_key:
            self._confirming_key = key
            self.confirm_timer.start()
            self._show_rows(self._safe_fetch(), self.search.text(), keep_row=index)
            return
        self.reset_state()
        super()._on_remove_row(index)

    def reset_state(self) -> None:
        self._confirming_key = None
        self.confirm_timer.stop()

    def _expire_confirmation(self) -> None:
        self._confirming_key = None
        self._show_rows(self._safe_fetch(), self.search.text(), keep_row=max(0, self.list.currentRow()))
