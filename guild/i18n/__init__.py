from __future__ import annotations
from guild.i18n import en, es, pt_br

PT_BR = "pt-BR"
EN = "en"
ES = "es"
LANGUAGES = (PT_BR, EN, ES)
DEFAULT_LANGUAGE = PT_BR

LANGUAGE_NAMES = {PT_BR: "Português (Brasil)", EN: "English", ES: "Español"}
QT_LOCALES = {PT_BR: "pt_BR", EN: "en_US", ES: "es_ES"}
ACCEPT_LANGUAGES = {
    PT_BR: "pt-BR,pt;q=0.9,en;q=0.8",
    EN: "en-US,en;q=0.9",
    ES: "es-ES,es;q=0.9,en;q=0.8",
}

CATALOGS = {PT_BR: pt_br.TEXTS, EN: en.TEXTS, ES: es.TEXTS}

_current = DEFAULT_LANGUAGE

def current() -> str:
    return _current

def set_language(code: str) -> None:
    global _current
    if code not in CATALOGS:
        raise ValueError(f"Idioma desconhecido: {code}")
    _current = code

def tr(key: str, **values) -> str:
    text = CATALOGS[_current].get(key)
    if text is None:
        text = CATALOGS[DEFAULT_LANGUAGE].get(key, key)
    return text.format(**values) if values else text

def accept_language() -> str:
    return ACCEPT_LANGUAGES[_current]
