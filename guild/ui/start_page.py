from __future__ import annotations
import base64
import json
from functools import lru_cache
from html import escape
from pathlib import Path
from urllib.parse import parse_qsl

from PySide6.QtCore import QUrl

from guild import i18n
from guild.i18n import tr

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
SEARCH_HOST = "start.guild.invalid"
SEARCH_URL = f"https://{SEARCH_HOST}/"
SEARCH_FIELD = "q"
MARKER = "guildStart"
THEME_NAMES = {False: "light", True: "dark"}

def theme_name(dark: bool) -> str:
    return THEME_NAMES[bool(dark)]

@lru_cache(maxsize=None)
def _template(name: str) -> str:
    return (ASSETS_DIR / f"start_{name}.html").read_text(encoding="utf-8")

@lru_cache(maxsize=None)
def _logo(name: str) -> str:
    data = (ASSETS_DIR / f"start_logo_{name}.png").read_bytes()
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")

def html_for(dark: bool) -> str:
    name = theme_name(dark)
    text = escape(tr("address.placeholder"), quote=True)
    return (
        _template(name)
        .replace("__LANG__", escape(i18n.current(), quote=True))
        .replace("__SEARCH_URL__", SEARCH_URL)
        .replace("__PLACEHOLDER__", text)
        .replace("__LOGO__", _logo(name))
    )

def refresh_script(dark: bool) -> str:
    name = theme_name(dark)
    return (
        "(function(){"
        f"var current=document.documentElement.dataset.{MARKER};"
        f"if(current===undefined||current==={json.dumps(name)}){{return 0}}"
        f"document.open();document.write({json.dumps(html_for(dark))});document.close();"
        "return 1})()"
    )

def is_search_url(url: QUrl) -> bool:
    return url.scheme() == "https" and url.host() == SEARCH_HOST

def search_text(url: QUrl) -> str:
    query = url.query(QUrl.ComponentFormattingOption.FullyEncoded)
    for key, value in parse_qsl(query, keep_blank_values=True):
        if key == SEARCH_FIELD:
            return value
    return ""
