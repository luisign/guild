from __future__ import annotations
import ipaddress
import re
from urllib.parse import quote_plus, urlsplit
from guild.utils.constants import BLANK_URL, DEFAULT_SEARCH_ENGINE, SEARCH_ENGINES, VIEW_SOURCE_PREFIX

DEFAULT_SEARCH_URL = SEARCH_ENGINES[DEFAULT_SEARCH_ENGINE]

_EXPLICIT_PREFIXES = ("http://", "https://", "file://")

_LABEL_RE = re.compile(r"^[^\W_](?:[\w-]*[^\W_])?$")

SAVEABLE_SCHEMES = ("http", "https", "file")

def is_saveable_url(url: str) -> bool:
    try:
        return urlsplit(url).scheme.lower() in SAVEABLE_SCHEMES
    except ValueError:
        return False

def build_search_url(query: str, template: str = DEFAULT_SEARCH_URL) -> str:
    return template.replace("{query}", quote_plus(query.strip()))

def resolve_input(text: str, search_template: str = DEFAULT_SEARCH_URL) -> str | None:
    text = text.strip()
    if not text:
        return None

    lowered = text.lower()
    if lowered == BLANK_URL:
        return BLANK_URL

    if lowered.startswith(VIEW_SOURCE_PREFIX):
        return _resolve_view_source(text, search_template)

    for prefix in _EXPLICIT_PREFIXES:
        if lowered.startswith(prefix):
            if _is_valid_explicit_url(text, prefix):
                return prefix + text[len(prefix):]
            return build_search_url(text, search_template)

    guessed = _guess_bare_address(text)
    if guessed is not None:
        return guessed

    return build_search_url(text, search_template)

def _resolve_view_source(text: str, search_template: str) -> str:
    inner = text[len(VIEW_SOURCE_PREFIX):]
    lowered = inner.lower()
    for prefix in _EXPLICIT_PREFIXES:
        if lowered.startswith(prefix) and _is_valid_explicit_url(inner, prefix):
            return VIEW_SOURCE_PREFIX + prefix + inner[len(prefix):]
    return build_search_url(text, search_template)

def _is_valid_explicit_url(text: str, prefix: str) -> bool:
    if any(ch.isspace() for ch in text):
        return False
    if prefix == "file://":
        return len(text) > len(prefix)
    try:
        parts = urlsplit(text)
        _ = parts.port
    except ValueError:
        return False
    return bool(parts.hostname)

def _guess_bare_address(text: str) -> str | None:
    if any(ch.isspace() for ch in text):
        return None
    try:
        parts = urlsplit("//" + text)
        host = parts.hostname
        port = parts.port
    except ValueError:
        return None

    if not host or "@" in parts.netloc:
        return None

    if host == "localhost" or _is_ip(host):
        return "http://" + text

    if "." not in host:
        if port is not None and _LABEL_RE.match(host):
            return "http://" + text
        return None

    if _is_domain(host):
        return "https://" + text
    return None

def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True

def _is_domain(host: str) -> bool:
    labels = host.split(".")
    if len(labels) < 2:
        return False
    if not all(1 <= len(label) <= 63 and _LABEL_RE.match(label) for label in labels):
        return False
    tld = labels[-1]
    return (tld.isalpha() and len(tld) >= 2) or tld.startswith("xn--")
