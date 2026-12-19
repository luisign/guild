from __future__ import annotations

from functools import partial

from PySide6.QtCore import QObject, QPoint, QTimer
from PySide6.QtWebEngineCore import QWebEngineNewWindowRequest, QWebEngineProfile

from guild.ui.main_window import MainWindow
from guild.utils.constants import BLANK_URL
from guild.utils.url_utils import DEFAULT_SEARCH_URL

CASCADE_OFFSET = QPoint(30, 30)

class WindowManager(QObject):
    def __init__(
        self,
        search_template: str = DEFAULT_SEARCH_URL,
        profile: QWebEngineProfile | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._search_template = search_template
        self._profile = profile
        self._windows: list[MainWindow] = []

    @property
    def windows(self) -> list[MainWindow]:
        return list(self._windows)

    def open_window(
        self,
        start_url: str = BLANK_URL,
        request: QWebEngineNewWindowRequest | None = None,
        source: MainWindow | None = None,
    ) -> MainWindow:
        window = MainWindow(
            start_url=start_url,
            search_template=self._search_template,
            profile=self._profile,
            start_request=request,
        )
        window.new_window_requested.connect(partial(self._on_new_window_requested, window))
        window.closed.connect(self._on_closed)
        self._windows.append(window)
        if source is not None and not (source.isMaximized() or source.isFullScreen()):
            window.resize(source.size())
            window.move(source.pos() + CASCADE_OFFSET)
        window.show()
        window.raise_()
        window.activateWindow()
        return window

    def _on_new_window_requested(self, source: MainWindow, request) -> None:
        self.open_window(request=request, source=source)

    def _on_closed(self, window: MainWindow) -> None:
        QTimer.singleShot(0, self, partial(self._discard, window))

    def _discard(self, window: MainWindow) -> None:
        if window in self._windows:
            self._windows.remove(window)
        window.deleteLater()
