from __future__ import annotations
import logging
import sqlite3
import shiboken6
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QLabel, QToolButton
from guild.core.login_removal import remove_logins
from guild.core.logins import site_of
from guild.i18n import tr
from guild.ui.list_panel import ListPanel, PanelRow
from guild.utils.time_format import format_visit_time

logger = logging.getLogger("guild.logins")

CONFIRM_TIMEOUT_MS = 4000
NOTE_INDEX = 1

def _count_text(one: str, other: str, count: int) -> str:
    return tr(one) if count == 1 else tr(other, count=count)

class LoginsPanel(ListPanel):
    @property
    def heading(self) -> str:
        return tr("logins.heading")

    @property
    def search_hint(self) -> str:
        return tr("logins.search")

    @property
    def empty_message(self) -> str:
        return tr("logins.empty")

    def __init__(self, storage, worker, parent=None, unavailable_message: str | None = None):
        self._worker = worker
        self._confirming_key: tuple[str, str] | None = None
        self._confirming_all = False
        self._busy = False
        self._failure = ""
        super().__init__(storage, parent, unavailable_message)
        self.clear_button = QToolButton()
        self.clear_button.setObjectName("PanelTextButton")
        self.clear_button.setText(tr("logins.remove_all"))
        self.clear_button.setToolTip(tr("logins.remove_all_tip"))
        self.clear_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clear_button.setProperty("confirming", False)
        self.clear_button.setEnabled(False)
        self.header_layout.insertWidget(self.header_layout.count() - 1, self.clear_button)
        self.note = QLabel()
        self.note.setObjectName("PanelNote")
        self.note.setWordWrap(True)
        self.note.hide()
        self.layout().insertWidget(NOTE_INDEX, self.note)
        self.confirm_timer = QTimer(self)
        self.confirm_timer.setSingleShot(True)
        self.confirm_timer.setInterval(CONFIRM_TIMEOUT_MS)
        self.confirm_timer.timeout.connect(self._expire_confirmation)
        self.clear_button.clicked.connect(self._on_clear_clicked)

    @property
    def confirming_key(self) -> tuple[str, str] | None:
        return self._confirming_key

    @property
    def confirming_all(self) -> bool:
        return self._confirming_all

    @property
    def busy(self) -> bool:
        return self._busy

    def fetch(self, query: str) -> list[PanelRow]:
        needle = query.strip().casefold()
        found = []
        for login in self._storage.logins():
            site = site_of(login.origin)
            if needle and needle not in site and needle not in login.username.casefold():
                continue
            found.append(login)
        found.sort(key=lambda login: (site_of(login.origin), login.username.casefold(), login.origin))
        rows = []
        for login in found:
            key = (login.origin, login.username)
            subtitle = tr("logins.confirm_remove") if key == self._confirming_key else login.username
            rows.append(PanelRow(key, site_of(login.origin), subtitle, login.origin, format_visit_time(login.saved_at)))
        return rows

    def rows_shown(self) -> None:
        removable = self._storage.persistent and self._worker.available and not self._busy
        self.clear_button.setEnabled(removable and bool(self.rows or self.search.text().strip()))
        self._sync_note()

    def reset_state(self) -> None:
        self.confirm_timer.stop()
        self._confirming_key = None
        self._failure = ""
        self._set_confirming_all(False)

    def _sync_note(self) -> None:
        if self._failure:
            text = self._failure
        elif self._rows and not self._worker.available:
            text = tr("logins.unavailable")
        else:
            text = ""
        self.note.setProperty("failed", bool(self._failure))
        style = self.note.style()
        style.unpolish(self.note)
        style.polish(self.note)
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def _set_confirming_all(self, confirming: bool) -> None:
        self._confirming_all = confirming
        if confirming:
            text = _count_text("logins.confirm_all_one", "logins.confirm_all_other", self._total())
        else:
            text = tr("logins.remove_all")
        self.clear_button.setProperty("confirming", confirming)
        self.clear_button.setText(text)
        style = self.clear_button.style()
        style.unpolish(self.clear_button)
        style.polish(self.clear_button)

    def _total(self) -> int:
        try:
            return len(self._storage.logins())
        except sqlite3.Error as error:
            logger.warning("Não foi possível contar os logins: %s", error)
            return 0

    def _expire_confirmation(self) -> None:
        self._confirming_key = None
        self._set_confirming_all(False)
        self._show_rows(self._safe_fetch(), self.search.text(), keep_row=max(0, self.list.currentRow()))

    def _on_remove_row(self, index: int) -> None:
        if self._busy or not 0 <= index < len(self._rows):
            return
        if not self._worker.available:
            self._sync_note()
            return
        key = self._rows[index].key
        if key != self._confirming_key:
            self._confirming_key = key
            self._set_confirming_all(False)
            self._failure = ""
            self.confirm_timer.start()
            self._show_rows(self._safe_fetch(), self.search.text(), keep_row=index)
            return
        self.confirm_timer.stop()
        self._confirming_key = None
        self._start_removal([key])

    def _on_clear_clicked(self) -> None:
        if self._busy or not self._worker.available:
            return
        if not self._confirming_all:
            self._confirming_key = None
            self._failure = ""
            self._set_confirming_all(True)
            self.confirm_timer.start()
            self._show_rows(self._safe_fetch(), self.search.text(), keep_row=max(0, self.list.currentRow()))
            return
        self.confirm_timer.stop()
        self._set_confirming_all(False)
        try:
            entries = [(login.origin, login.username) for login in self._storage.logins()]
        except sqlite3.Error as error:
            logger.warning("Não foi possível ler os logins: %s", error)
            return
        self._start_removal(entries)

    def _start_removal(self, entries: list[tuple[str, str]]) -> None:
        self._busy = True
        self.clear_button.setEnabled(False)
        remove_logins(self._storage, self._worker, entries, self._removed)

    def _removed(self, failed: list[tuple[str, str]]) -> None:
        if not shiboken6.isValid(self):
            return
        self._busy = False
        self._failure = _count_text("logins.failed_one", "logins.failed_other", len(failed)) if failed else ""
        self.refresh()
        self.removed.emit()
