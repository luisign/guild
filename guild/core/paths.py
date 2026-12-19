from __future__ import annotations
from pathlib import Path
from PySide6.QtCore import QStandardPaths
from guild.utils.constants import DESKTOP_ID

DATABASE_NAME = "guild.db"
PROFILE_DIR_NAME = "profile"
HTTP_CACHE_DIR_NAME = "http"

_Location = QStandardPaths.StandardLocation

def _under(location: QStandardPaths.StandardLocation) -> Path:
    return Path(QStandardPaths.writableLocation(location)) / DESKTOP_ID

def data_dir() -> Path:
    return _under(_Location.GenericDataLocation)

def config_dir() -> Path:
    return _under(_Location.GenericConfigLocation)

def cache_dir() -> Path:
    return _under(_Location.GenericCacheLocation)

def database_path() -> Path:
    return data_dir() / DATABASE_NAME

def profile_storage_dir() -> Path:
    return data_dir() / PROFILE_DIR_NAME

def profile_cache_dir() -> Path:
    return cache_dir() / HTTP_CACHE_DIR_NAME

def ensure_dirs() -> None:
    for directory in (data_dir(), config_dir(), cache_dir(), profile_storage_dir(), profile_cache_dir()):
        directory.mkdir(parents=True, exist_ok=True)
