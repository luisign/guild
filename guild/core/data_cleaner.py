from __future__ import annotations
import time
from PySide6.QtCore import QUrl

HISTORY = "history"
SEARCHES = "searches"
COOKIES = "cookies"
CACHE = "cache"
PERMISSIONS = "permissions"

ALL_KINDS = (HISTORY, SEARCHES, COOKIES, CACHE, PERMISSIONS)
WHOLE_PERIOD_KINDS = (COOKIES, CACHE, PERMISSIONS)

HOUR = "hour"
DAY = "day"
WEEK = "week"
MONTH = "month"
ALL_TIME = "all"

PERIODS = (HOUR, DAY, WEEK, MONTH, ALL_TIME)
PERIOD_SECONDS = {HOUR: 3600, DAY: 24 * 3600, WEEK: 7 * 24 * 3600, MONTH: 28 * 24 * 3600}

def period_start(period: str, now: float | None = None) -> int | None:
    if period not in PERIODS:
        raise ValueError(f"Período desconhecido: {period!r}")
    if period == ALL_TIME:
        return None
    return int(time.time() if now is None else now) - PERIOD_SECONDS[period]

class DataCleaner:
    def __init__(self, profile, storage):
        self._profile = profile
        self._storage = storage

    def clear(self, kinds=ALL_KINDS, period: str = ALL_TIME, now: float | None = None) -> list[str]:
        chosen = set(kinds)
        unknown = chosen - set(ALL_KINDS)
        if unknown:
            raise ValueError(f"Tipos desconhecidos: {sorted(unknown)}")
        since = period_start(period, now)
        if since is not None and chosen & set(WHOLE_PERIOD_KINDS):
            raise ValueError("Cookies, cache e permissões só podem ser apagados de todo o período")
        steps = (
            (HISTORY, lambda: self._clear_history(since)),
            (SEARCHES, lambda: self._clear_searches(since)),
            (COOKIES, self._clear_cookies),
            (CACHE, self._clear_cache),
            (PERMISSIONS, self._clear_permissions),
        )
        failed = []
        for name, step in steps:
            if name not in chosen:
                continue
            try:
                step()
            except Exception:
                failed.append(name)
        return failed

    def _clear_history(self, since: int | None) -> None:
        if since is None:
            self._storage.clear_visits()
            self._profile.clearAllVisitedLinks()
            return
        forgotten = self._storage.clear_visits_since(since)
        if forgotten:
            self._profile.clearVisitedLinks([QUrl(url) for url in forgotten])

    def _clear_searches(self, since: int | None) -> None:
        if since is None:
            self._storage.clear_typed()
        else:
            self._storage.clear_typed_since(since)

    def _clear_cookies(self) -> None:
        self._profile.cookieStore().deleteAllCookies()

    def _clear_cache(self) -> None:
        self._profile.clearHttpCache()

    def _clear_permissions(self) -> None:
        for permission in self._profile.listAllPermissions():
            permission.reset()
