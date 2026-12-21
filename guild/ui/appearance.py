from __future__ import annotations
from typing import Callable
from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QApplication
from guild.core.settings import KEY_THEME, THEME_DARK, THEME_LIGHT, THEME_SYSTEM, Settings
from guild.ui import theme

def system_scheme_name(app: QApplication) -> str:
    return theme.MODE_DARK if app.styleHints().colorScheme() == Qt.ColorScheme.Dark else theme.MODE_LIGHT

class Appearance(QObject):
    def __init__(
        self,
        settings: Settings,
        app: QApplication | None = None,
        system_scheme: Callable[[], str] | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._settings = settings
        self._app = app if app is not None else QApplication.instance()
        self._system_scheme = system_scheme
        self._busy = False
        settings.changed.connect(self._on_setting_changed)
        self._app.styleHints().colorSchemeChanged.connect(self._on_system_changed)
        self.refresh()

    @property
    def mode(self) -> str:
        return self._settings.theme

    def resolved(self) -> str:
        mode = self.mode
        if mode == THEME_DARK:
            return theme.MODE_DARK
        if mode == THEME_LIGHT:
            return theme.MODE_LIGHT
        if self._system_scheme is not None:
            return self._system_scheme()
        return system_scheme_name(self._app)

    def refresh(self) -> None:
        if self._busy:
            return
        self._busy = True
        try:
            hints = self._app.styleHints()
            mode = self.mode
            if mode == THEME_SYSTEM:
                hints.unsetColorScheme()
            else:
                hints.setColorScheme(Qt.ColorScheme.Dark if mode == THEME_DARK else Qt.ColorScheme.Light)
            theme.apply(self.resolved())
            self._app.setPalette(theme.application_palette())
        finally:
            self._busy = False

    def _on_setting_changed(self, key: str) -> None:
        if key == KEY_THEME:
            self.refresh()

    def _on_system_changed(self, *_args) -> None:
        if self.mode == THEME_SYSTEM:
            self.refresh()
