from __future__ import annotations
import re
import unicodedata

SHOWN = 5
MAX_LENGTH = 2048

_SPACES = re.compile(r"\s+")
_SCHEMES = ("https://", "http://")
_WWW = "www."

def _fold(text: str) -> str:
    value = unicodedata.normalize("NFKD", text.casefold())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return _SPACES.sub(" ", value).lstrip()

def _without_prefix(value: str) -> str:
    for scheme in _SCHEMES:
        if value.startswith(scheme):
            value = value[len(scheme):]
            break
    if value.startswith(_WWW):
        value = value[len(_WWW):]
    return value

def entry_key(text: str) -> str:
    return _without_prefix(_fold(text)).rstrip()

def query_key(text: str) -> str:
    return _without_prefix(_fold(text))

def is_recordable(text: str) -> bool:
    stripped = text.strip()
    return bool(stripped) and len(stripped) <= MAX_LENGTH

def _starts_a_word(key: str, query: str) -> bool:
    index = key.find(" ")
    while index != -1:
        if key.startswith(query, index + 1):
            return True
        index = key.find(" ", index + 1)
    return False

def suggest(entries: list[str], query: str, limit: int = SHOWN) -> list[str]:
    wanted = query_key(query)
    seen: set[str] = set()
    from_start: list[str] = []
    from_word: list[str] = []
    for text in entries:
        key = entry_key(text)
        if not key or key in seen:
            continue
        if not wanted or key.startswith(wanted):
            bucket = from_start
        elif _starts_a_word(key, wanted):
            bucket = from_word
        else:
            continue
        seen.add(key)
        bucket.append(text)
        if not wanted and len(bucket) >= limit:
            break
    return (from_start + from_word)[:limit]
