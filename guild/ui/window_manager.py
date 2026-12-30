from __future__ import annotations
import logging
import sqlite3
from functools import partial
from pathlib import Path
from typing import Callable
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QTimer
from PySide6.QtWebEngineCore import QWebEngineNewWindowRequest, QWebEngineProfile
from guild.core.session import SessionSnapshot
from guild.core.session_recorder import SAVE_DELAY_MS, SessionRecorder
from guild.core.settings import Settings
from guild.core.storage import NullStorage
from guild.core.vault_worker import VaultWorker
from guild.ui.appearance import Appearance
from guild.ui.browser_profile import create_private_profile
from guild.ui.main_window import MainWindow
from guild.utils.constants import BLANK_URL

CASCADE_OFFSET = QPoint(30, 30)

logger = logging.getLogger("guild.session")

class WindowManager(QObject):
    def __init__(
        self,
        search_template: str | None = None,
        profile: QWebEngineProfile | None = None,
        parent: QObject | None = None,
        storage=None,
        restore_session: bool | None = None,
        save_delay_ms: int = SAVE_DELAY_MS,
        download_folder: Callable[[], Path] | None = None,
        settings: Settings | None = None,
        vault: VaultWorker | None = None,
    ):
        super().__init__(parent)
        self._vault = vault
        self._settings = settings if settings is not None else Settings(parent=self)
        self._appearance = Appearance(self._settings, parent=self)
        self._search_template = search_template
        self._profile = profile
        self._storage = storage if storage is not None else NullStorage()
        self._restore_session = restore_session
        self._download_folder = download_folder
        self._save_delay_ms = save_delay_ms
        self._windows: list[MainWindow] = []
        self._main: MainWindow | None = None
        self._main_assigned = False
        self._recorder: SessionRecorder | None = None
        self._private_users: dict[QWebEngineProfile, set[MainWindow]] = {}

    @property
    def settings(self) -> Settings:
        return self._settings

    @property
    def windows(self) -> list[MainWindow]:
        return list(self._windows)

    @property
    def main_window(self) -> MainWindow | None:
        return self._main

    @property
    def recorder(self) -> SessionRecorder | None:
        return self._recorder

    def _load_session(self) -> SessionSnapshot | None:
        restore = self.settings.restores_session if self._restore_session is None else self._restore_session
        if not (restore and self._storage.persistent):
            return None
        try:
            return self._storage.load_session()
        except sqlite3.Error as error:
            logger.warning("Não foi possível ler a sessão: %s", error)
            return None

    def open_window(
        self,
        start_url: str = BLANK_URL,
        request: QWebEngineNewWindowRequest | None = None,
        source: MainWindow | None = None,
    ) -> MainWindow:
        is_main = not self._main_assigned and request is None and source is None
        session = self._load_session() if is_main else None
        window = MainWindow(
            start_url=start_url,
            search_template=self._search_template,
            profile=self._profile,
            start_request=request,
            session=session,
            storage=self._storage,
            download_folder=self._download_folder,
            settings=self._settings,
            vault=self._vault,
        )
        self._register(window)
        if is_main:
            self._main_assigned = True
            self._main = window
            if self._storage.persistent:
                self._recorder = SessionRecorder(window.manager, self._storage, self._save_delay_ms, self)
                self._recorder.touch()
        self._present(window, source)
        return window

    def open_private_window(
        self,
        start_url: str = BLANK_URL,
        request: QWebEngineNewWindowRequest | None = None,
        source: MainWindow | None = None,
    ) -> MainWindow:
        if request is not None and source is not None and source.private:
            profile = source.profile
        else:
            profile = create_private_profile(self)
        window = MainWindow(
            start_url=start_url,
            search_template=self._search_template,
            profile=profile,
            start_request=request,
            private=True,
            download_folder=self._download_folder,
            settings=self._settings,
        )
        self._private_users.setdefault(profile, set()).add(window)
        self._register(window)
        self._present(window, source)
        return window

    def _register(self, window: MainWindow) -> None:
        window.new_window_requested.connect(partial(self._on_new_window_requested, window))
        window.private_window_requested.connect(partial(self._on_private_window_requested, window))
        window.closed.connect(self._on_closed)
        self._windows.append(window)

    @staticmethod
    def _present(window: MainWindow, source: MainWindow | None) -> None:
        if source is not None and not (source.isMaximized() or source.isFullScreen()):
            window.resize(source.size())
            window.move(source.pos() + CASCADE_OFFSET)
        window.show()
        window.raise_()
        window.activateWindow()

    def flush_session(self) -> None:
        if self._recorder is not None:
            self._recorder.flush()

    def shutdown(self) -> None:
        for window in list(self._windows):
            window.close()
        for window in list(self._windows):
            self._discard(window)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def _on_new_window_requested(self, source: MainWindow, request) -> None:
        if request is not None and source.private:
            self.open_private_window(request=request, source=source)
        else:
            self.open_window(request=request, source=source)

    def _on_private_window_requested(self, source: MainWindow) -> None:
        self.open_private_window(source=source)

    def _on_closed(self, window: MainWindow) -> None:
        if window is self._main:
            self._finish_session()
        QTimer.singleShot(0, self, partial(self._discard, window))

    def _finish_session(self) -> None:
        recorder, self._recorder = self._recorder, None
        self._main = None
        if recorder is not None:
            recorder.stop()
            recorder.deleteLater()

    def _discard(self, window: MainWindow) -> None:
        if window not in self._windows:
            return
        self._windows.remove(window)
        profile = window.profile if window.private else None
        window.deleteLater()
        if profile is not None:
            self._release_private_profile(window, profile)

    def _release_private_profile(self, window: MainWindow, profile: QWebEngineProfile) -> None:
        users = self._private_users.get(profile)
        if users is None:
            return
        users.discard(window)
        if users:
            return
        del self._private_users[profile]
        window.destroyed.connect(profile.deleteLater)
