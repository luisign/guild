from __future__ import annotations
import logging
from pathlib import Path
from PySide6.QtCore import QObject, QSettings, Signal
from guild.core import paths
from guild.core.downloads import default_download_folder
from guild.i18n import DEFAULT_LANGUAGE, LANGUAGES
from guild.utils.constants import DEFAULT_SEARCH_ENGINE, SEARCH_ENGINES

FILE_NAME = "guild.conf"

STARTUP_RESTORE = "restore"
STARTUP_BLANK = "blank"
STARTUP_MODES = (STARTUP_RESTORE, STARTUP_BLANK)

THEME_SYSTEM = "system"
THEME_LIGHT = "light"
THEME_DARK = "dark"
THEME_MODES = (THEME_SYSTEM, THEME_LIGHT, THEME_DARK)
DEFAULT_THEME = THEME_SYSTEM

SCALES = (90, 100, 125, 150)
DEFAULT_SCALE = 100

KEY_STARTUP = "startup/mode"
KEY_THEME = "appearance/theme"
KEY_LANGUAGE = "appearance/language"
KEY_SCALE = "appearance/scale"
KEY_ENGINE = "search/engine"
KEY_FOLDER = "downloads/folder"

logger = logging.getLogger("guild.settings")

def settings_path() -> Path:
    return paths.config_dir() / FILE_NAME

class Settings(QObject):
    changed = Signal(str)

    def __init__(self, path: Path | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self._store = None if path is None else QSettings(str(path), QSettings.Format.IniFormat)
        self._memory: dict[str, str] = {}

    @property
    def persistent(self) -> bool:
        return self._store is not None

    def _read(self, key: str) -> str | None:
        if self._store is None:
            return self._memory.get(key)
        value = self._store.value(key)
        if isinstance(value, list):
            value = ",".join(str(part) for part in value)
        return value

    def _write(self, key: str, value: str | None) -> None:
        if self._store is None:
            if value is None:
                self._memory.pop(key, None)
            else:
                self._memory[key] = value
            return
        if value is None:
            self._store.remove(key)
        else:
            self._store.setValue(key, value)
        self._store.sync()
        if self._store.status() != QSettings.Status.NoError:
            logger.warning("Não foi possível gravar as preferências em %s", self._store.fileName())

    @property
    def startup(self) -> str:
        value = self._read(KEY_STARTUP)
        return value if value in STARTUP_MODES else STARTUP_RESTORE

    @property
    def restores_session(self) -> bool:
        return self.startup == STARTUP_RESTORE

    def set_startup(self, mode: str) -> None:
        if mode not in STARTUP_MODES:
            raise ValueError(f"Modo de início desconhecido: {mode}")
        if mode == self.startup:
            return
        self._write(KEY_STARTUP, mode)
        self.changed.emit(KEY_STARTUP)

    @property
    def theme(self) -> str:
        value = self._read(KEY_THEME)
        return value if value in THEME_MODES else DEFAULT_THEME

    def set_theme(self, mode: str) -> None:
        if mode not in THEME_MODES:
            raise ValueError(f"Tema desconhecido: {mode}")
        if mode == self.theme:
            return
        self._write(KEY_THEME, mode)
        self.changed.emit(KEY_THEME)

    @property
    def language(self) -> str:
        value = self._read(KEY_LANGUAGE)
        return value if value in LANGUAGES else DEFAULT_LANGUAGE

    def set_language(self, code: str) -> None:
        if code not in LANGUAGES:
            raise ValueError(f"Idioma desconhecido: {code}")
        if code == self.language:
            return
        self._write(KEY_LANGUAGE, code)
        self.changed.emit(KEY_LANGUAGE)

    @property
    def ui_scale(self) -> int:
        try:
            value = int(self._read(KEY_SCALE))
        except (TypeError, ValueError):
            return DEFAULT_SCALE
        return value if value in SCALES else DEFAULT_SCALE

    def set_ui_scale(self, percent: int) -> None:
        if isinstance(percent, bool) or not isinstance(percent, int) or percent not in SCALES:
            raise ValueError(f"Escala da interface desconhecida: {percent}")
        if percent == self.ui_scale:
            return
        self._write(KEY_SCALE, str(percent))
        self.changed.emit(KEY_SCALE)

    @property
    def search_engine(self) -> str:
        value = self._read(KEY_ENGINE)
        return value if value in SEARCH_ENGINES else DEFAULT_SEARCH_ENGINE

    def search_template(self) -> str:
        return SEARCH_ENGINES[self.search_engine]

    def set_search_engine(self, name: str) -> None:
        if name not in SEARCH_ENGINES:
            raise ValueError(f"Mecanismo de pesquisa desconhecido: {name}")
        if name == self.search_engine:
            return
        self._write(KEY_ENGINE, name)
        self.changed.emit(KEY_ENGINE)

    def custom_download_folder(self) -> Path | None:
        value = self._read(KEY_FOLDER)
        if not value:
            return None
        folder = Path(value)
        return folder if folder.is_absolute() else None

    def download_folder(self) -> Path:
        return self.custom_download_folder() or default_download_folder()

    def set_download_folder(self, folder: Path | str | None) -> None:
        target = None if folder is None else Path(folder)
        if target is not None and not target.is_absolute():
            raise ValueError(f"A pasta precisa ser um caminho completo: {folder}")
        if target == self.custom_download_folder():
            return
        self._write(KEY_FOLDER, None if target is None else str(target))
        self.changed.emit(KEY_FOLDER)
