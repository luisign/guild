from __future__ import annotations

HISTORY = "history"
SEARCHES = "searches"
COOKIES = "cookies"
CACHE = "cache"
PERMISSIONS = "permissions"

class DataCleaner:
    def __init__(self, profile, storage):
        self._profile = profile
        self._storage = storage

    def clear(self) -> list[str]:
        steps = (
            (HISTORY, self._clear_history),
            (SEARCHES, self._clear_searches),
            (COOKIES, self._clear_cookies),
            (CACHE, self._clear_cache),
            (PERMISSIONS, self._clear_permissions),
        )
        failed = []
        for name, step in steps:
            try:
                step()
            except Exception:
                failed.append(name)
        return failed

    def _clear_history(self) -> None:
        self._storage.clear_visits()
        self._profile.clearAllVisitedLinks()

    def _clear_searches(self) -> None:
        self._storage.clear_typed()

    def _clear_cookies(self) -> None:
        self._profile.cookieStore().deleteAllCookies()

    def _clear_cache(self) -> None:
        self._profile.clearHttpCache()

    def _clear_permissions(self) -> None:
        for permission in self._profile.listAllPermissions():
            permission.reset()
