from __future__ import annotations
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

MAX_COLLECTIONS = 5
MAX_NAME_LENGTH = 60

class CollectionError(Exception):
    pass

class CollectionsFull(CollectionError):
    pass

class CollectionNameTaken(CollectionError):
    pass

class InvalidCollectionName(CollectionError):
    pass

class CollectionNotFound(CollectionError):
    pass

class CollectionsUnavailable(CollectionError):
    pass

@dataclass(frozen=True)
class Collection:
    id: int
    name: str
    saved_at: int
    page_count: int

def clean_name(name: str) -> str:
    return " ".join(name.split())

def name_key(name: str) -> str:
    decomposed = unicodedata.normalize("NFKD", clean_name(name))
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()

def validate_name(name: str) -> str:
    cleaned = clean_name(name)
    if not cleaned or len(cleaned) > MAX_NAME_LENGTH:
        raise InvalidCollectionName(name)
    return cleaned

def comparable_url(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    path = parts.path.rstrip("/")
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, parts.query, ""))
