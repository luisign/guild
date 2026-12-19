from __future__ import annotations
import logging
import sqlite3
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QToolButton
from guild.ui.list_panel import ROW_LIMIT, ListPanel, PanelRow
from guild.utils.time_format import format_visit_time

logger = logging.getLogger("guild.panels")

CONFIRM_TIMEOUT_MS = 4000
CLEAR_TEXT = "Limpar tudo"
CONFIRM_TEXT = "Apagar todo o histórico?"

class HistoryPanel(ListPanel):
    heading = "Histórico"
    search_hint = "Pesquisar no histórico"
    empty_message = "Nenhuma página visitada ainda."

    def __init__(self, storage, parent=None, unavailable_message: str | None = None):
        super().__init__(storage, parent, unavailable_message)
        self.clear_button = QToolButton()
        self.clear_button.setObjectName("PanelTextButton")
        self.clear_button.setText(CLEAR_TEXT)
        self.clear_button.setToolTip("Apagar todo o histórico")
        self.clear_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clear_button.setProperty("confirming", False)
        self.header_layout.insertWidget(self.header_layout.count() - 1, self.clear_button)
        self.confirm_timer = QTimer(self)
        self.confirm_timer.setSingleShot(True)
        self.confirm_timer.setInterval(CONFIRM_TIMEOUT_MS)
        self.confirm_timer.timeout.connect(self.reset_state)
        self.clear_button.clicked.connect(self._on_clear_clicked)
        self.clear_button.setEnabled(False)

    @property
    def confirming(self) -> bool:
        return bool(self.clear_button.property("confirming"))

    def fetch(self, query: str) -> list[PanelRow]:
        return [
            PanelRow(visit.id, visit.title or visit.url, visit.url, visit.url, format_visit_time(visit.visited_at))
            for visit in self._storage.visits(limit=ROW_LIMIT, query=query)
        ]

    def delete(self, row: PanelRow) -> None:
        self._storage.delete_visit(row.key)

    def rows_shown(self) -> None:
        self.clear_button.setEnabled(self._storage.persistent and bool(self.rows or self.search.text().strip()))

    def reset_state(self) -> None:
        self.confirm_timer.stop()
        self._set_confirming(False)

    def _set_confirming(self, confirming: bool) -> None:
        self.clear_button.setProperty("confirming", confirming)
        self.clear_button.setText(CONFIRM_TEXT if confirming else CLEAR_TEXT)
        style = self.clear_button.style()
        style.unpolish(self.clear_button)
        style.polish(self.clear_button)

    def _on_clear_clicked(self) -> None:
        if not self.confirming:
            self._set_confirming(True)
            self.confirm_timer.start()
            return
        self.reset_state()
        try:
            self._storage.clear_visits()
        except sqlite3.Error as error:
            logger.warning("Não foi possível limpar o histórico: %s", error)
            return
        self.refresh()
        self.removed.emit()
