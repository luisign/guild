from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QGuiApplication

from guild.ui.app_icon import ICON_PATH, app_icon
from guild.utils.constants import APP_NAME, DESKTOP_ID
from guild.utils.process_name import set_process_name

def apply_identity(app: QGuiApplication, icon_path: Path | str | None = None) -> bool:
    app.setDesktopFileName(DESKTOP_ID)
    set_process_name(APP_NAME)
    icon = app_icon(icon_path or ICON_PATH)
    if icon is None:
        return False
    app.setWindowIcon(icon)
    return True
