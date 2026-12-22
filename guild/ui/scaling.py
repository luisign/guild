from __future__ import annotations
import os
from pathlib import Path
from guild.core.settings import DEFAULT_SCALE, Settings

ENV_VAR = "QT_SCALE_FACTOR"

_active = 1.0

def set_active(factor: float) -> None:
    global _active
    _active = factor

def active() -> float:
    return _active

def page_zoom() -> float:
    return 1.0 / _active

def prepare(path: Path) -> float:
    percent = Settings(path).ui_scale
    if ENV_VAR in os.environ or percent == DEFAULT_SCALE:
        set_active(1.0)
        return 1.0
    factor = percent / 100
    os.environ[ENV_VAR] = f"{factor:g}"
    set_active(factor)
    return factor
