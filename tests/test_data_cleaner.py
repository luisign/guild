import itertools
import sqlite3
import time
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QUrl
from PySide6.QtNetwork import QNetworkCookie
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEnginePermission
from shiboken6 import delete as delete_qobject
from guild.core.data_cleaner import (
    ALL_KINDS,
    ALL_TIME,
    CACHE,
    COOKIES,
    DAY,
    HISTORY,
    HOUR,
    MONTH,
    PERIODS,
    PERMISSIONS,
    SEARCHES,
    WEEK,
    WHOLE_PERIOD_KINDS,
    DataCleaner,
    period_start,
)
from guild.core.session import SessionPage, SessionSnapshot
from guild.core.storage import Storage
from guild.ui.browser_profile import create_normal_profile
from tests.helpers import run_js, serve_directory, wait_until

class FakeCookieStore:
    def __init__(self, log):
        self.log = log

    def deleteAllCookies(self):
        self.log.append("cookies")

class FakePermission:
    def __init__(self, log):
        self.log = log

    def reset(self):
        self.log.append("permission")

class FakeProfile:
    def __init__(self, permissions=2, failing=None):
        self.log = []
        self.permissions = permissions
        self.failing = failing
        self.forgotten = []

    def _step(self, name):
        if self.failing == name:
            raise RuntimeError(name)
        self.log.append(name)

    def clearAllVisitedLinks(self):
        self._step("links")

    def clearVisitedLinks(self, urls):
        self._step("forgot")
        self.forgotten = [url.toString() for url in urls]

    def cookieStore(self):
        if self.failing == "cookies":
            raise RuntimeError("cookies")
        return FakeCookieStore(self.log)

    def clearHttpCache(self):
        self._step("cache")

    def listAllPermissions(self):
        if self.failing == "permissions":
            raise RuntimeError("permissions")
        return [FakePermission(self.log) for _ in range(self.permissions)]

class FakeStorage:
    def __init__(self, error=None, typed_error=None, forgotten=()):
        self.error = error
        self.typed_error = typed_error
        self.forgotten = list(forgotten)
        self.cleared = 0
        self.typed_cleared = 0
        self.visits_since = []
        self.typed_since = []

    def clear_visits(self):
        if self.error:
            raise self.error
        self.cleared += 1
        return 0

    def clear_typed(self):
        if self.typed_error:
            raise self.typed_error
        self.typed_cleared += 1
        return 0

    def clear_visits_since(self, since):
        if self.error:
            raise self.error
        self.visits_since.append(since)
        return list(self.forgotten)

    def clear_typed_since(self, since):
        if self.typed_error:
            raise self.typed_error
        self.typed_since.append(since)
        return 0

NOW = 1_000_000

def touched(profile, storage):
    found = set()
    if storage.cleared or storage.visits_since:
        found.add(HISTORY)
    if storage.typed_cleared or storage.typed_since:
        found.add(SEARCHES)
    if "cookies" in profile.log:
        found.add(COOKIES)
    if "cache" in profile.log:
        found.add(CACHE)
    if "permission" in profile.log:
        found.add(PERMISSIONS)
    return found

def subsets(items):
    return [combo for size in range(len(items) + 1) for combo in itertools.combinations(items, size)]

def test_a_full_cleaning_touches_everything_once():
    profile, storage = FakeProfile(permissions=2), FakeStorage()
    assert DataCleaner(profile, storage).clear() == []
    assert storage.cleared == 1
    assert storage.typed_cleared == 1
    assert profile.log.count("links") == 1
    assert profile.log.count("cookies") == 1
    assert profile.log.count("cache") == 1
    assert profile.log.count("permission") == 2

def test_cleaning_with_no_saved_permissions_works():
    profile = FakeProfile(permissions=0)
    assert DataCleaner(profile, FakeStorage()).clear() == []
    assert "permission" not in profile.log

@pytest.mark.parametrize(
    ("failing", "name"),
    [("cookies", COOKIES), ("cache", CACHE), ("permissions", PERMISSIONS)],
)
def test_a_failing_step_is_reported_and_the_others_still_run(failing, name):
    profile, storage = FakeProfile(failing=failing), FakeStorage()
    assert DataCleaner(profile, storage).clear() == [name]
    assert storage.cleared == 1
    done = {"cookies": "cookies", "cache": "cache", "permissions": "permission"}
    for other, entry in done.items():
        if other != failing:
            assert entry in profile.log

def test_a_failing_history_is_reported_and_the_others_still_run():
    profile = FakeProfile()
    storage = FakeStorage(error=sqlite3.OperationalError("database is locked"))
    assert DataCleaner(profile, storage).clear() == [HISTORY]
    assert "cookies" in profile.log
    assert "cache" in profile.log
    assert "permission" in profile.log

def test_every_failure_is_listed_in_order():
    profile = FakeProfile()
    profile.cookieStore = lambda: (_ for _ in ()).throw(RuntimeError())
    profile.clearHttpCache = lambda: (_ for _ in ()).throw(RuntimeError())
    storage = FakeStorage(error=sqlite3.Error())
    assert DataCleaner(profile, storage).clear() == [HISTORY, COOKIES, CACHE]

def test_a_failing_recent_searches_step_is_reported_and_the_others_still_run():
    profile = FakeProfile()
    storage = FakeStorage(typed_error=sqlite3.OperationalError("database is locked"))
    assert DataCleaner(profile, storage).clear() == [SEARCHES]
    assert storage.cleared == 1
    assert "links" in profile.log and "cookies" in profile.log and "cache" in profile.log

def test_every_step_failing_is_listed_in_cleaning_order():
    profile = FakeProfile(failing="permissions")
    profile.cookieStore = lambda: (_ for _ in ()).throw(RuntimeError())
    profile.clearHttpCache = lambda: (_ for _ in ()).throw(RuntimeError())
    storage = FakeStorage(error=sqlite3.Error(), typed_error=sqlite3.Error())
    assert DataCleaner(profile, storage).clear() == [HISTORY, SEARCHES, COOKIES, CACHE, PERMISSIONS]

def test_clearing_forgets_the_recent_searches_but_keeps_favorites_and_the_session():
    storage = Storage()
    storage.add_typed("google.com")
    storage.add_typed("gatos pretos")
    storage.add_bookmark("https://example.com/", "Exemplo")
    assert DataCleaner(FakeProfile(), storage).clear() == []
    assert storage.typed() == []
    assert [b.url for b in storage.bookmarks()] == ["https://example.com/"]
    storage.close()

def test_bookmarks_and_the_saved_session_are_kept():
    storage = Storage()
    storage.add_visit("https://example.com/", "Exemplo")
    storage.add_bookmark("https://example.com/", "Exemplo")
    snapshot = SessionSnapshot((SessionPage(1, None, "https://example.com/", "Exemplo", 1.0, 2.0, 1),), 1)
    storage.save_session(snapshot)
    assert DataCleaner(FakeProfile(), storage).clear() == []
    assert storage.visits() == []
    assert [b.url for b in storage.bookmarks()] == ["https://example.com/"]
    assert storage.load_session() == snapshot
    storage.close()

def test_the_kinds_and_periods_are_the_ones_offered():
    assert ALL_KINDS == (HISTORY, SEARCHES, COOKIES, CACHE, PERMISSIONS)
    assert WHOLE_PERIOD_KINDS == (COOKIES, CACHE, PERMISSIONS)
    assert PERIODS == (HOUR, DAY, WEEK, MONTH, ALL_TIME)

def test_the_period_start_of_each_period():
    assert period_start(ALL_TIME, NOW) is None
    assert period_start(HOUR, NOW) == NOW - 3600
    assert period_start(DAY, NOW) == NOW - 86_400
    assert period_start(WEEK, NOW) == NOW - 7 * 86_400
    assert period_start(MONTH, NOW) == NOW - 28 * 86_400

def test_the_period_start_drops_the_fraction_of_a_second():
    assert period_start(HOUR, NOW + 0.9) == NOW - 3600

def test_the_period_start_defaults_to_the_current_time():
    before = int(time.time())
    start = period_start(DAY)
    after = int(time.time())
    assert before - 86_400 <= start <= after - 86_400

def test_an_unknown_period_is_refused():
    for name in ("year", "", "HOUR"):
        with pytest.raises(ValueError):
            period_start(name)

@pytest.mark.parametrize("chosen", subsets(ALL_KINDS), ids=lambda combo: "+".join(combo) or "none")
def test_only_the_chosen_kinds_are_cleaned(chosen):
    profile, storage = FakeProfile(permissions=1), FakeStorage()
    assert DataCleaner(profile, storage).clear(chosen) == []
    assert touched(profile, storage) == set(chosen)

@pytest.mark.parametrize("chosen", subsets((HISTORY, SEARCHES)), ids=lambda combo: "+".join(combo) or "none")
@pytest.mark.parametrize("period", [HOUR, DAY, WEEK, MONTH])
def test_a_limited_period_cleans_only_the_chosen_kinds_that_support_it(chosen, period):
    profile, storage = FakeProfile(permissions=1), FakeStorage()
    assert DataCleaner(profile, storage).clear(chosen, period, now=NOW) == []
    assert touched(profile, storage) == set(chosen)

@pytest.mark.parametrize(
    ("period", "seconds"),
    [(HOUR, 3600), (DAY, 86_400), (WEEK, 7 * 86_400), (MONTH, 28 * 86_400)],
)
def test_a_limited_period_clears_from_the_start_of_the_period(period, seconds):
    profile, storage = FakeProfile(), FakeStorage(forgotten=["https://a.com/"])
    assert DataCleaner(profile, storage).clear((HISTORY, SEARCHES), period, now=NOW) == []
    assert storage.visits_since == [NOW - seconds]
    assert storage.typed_since == [NOW - seconds]
    assert storage.cleared == 0 and storage.typed_cleared == 0
    assert "links" not in profile.log

def test_a_limited_history_forgets_only_the_addresses_left_without_visits():
    profile = FakeProfile()
    storage = FakeStorage(forgotten=["https://a.com/", "https://b.com/x?y=1"])
    assert DataCleaner(profile, storage).clear((HISTORY,), HOUR, now=NOW) == []
    assert profile.forgotten == ["https://a.com/", "https://b.com/x?y=1"]
    assert profile.log == ["forgot"]

def test_a_limited_history_with_nothing_forgotten_leaves_the_visited_links_alone():
    profile = FakeProfile()
    assert DataCleaner(profile, FakeStorage()).clear((HISTORY,), HOUR, now=NOW) == []
    assert profile.log == []

def test_the_whole_period_clears_everything_and_never_uses_the_range_calls():
    profile, storage = FakeProfile(), FakeStorage(forgotten=["https://a.com/"])
    assert DataCleaner(profile, storage).clear((HISTORY, SEARCHES), ALL_TIME, now=NOW) == []
    assert storage.cleared == 1 and storage.typed_cleared == 1
    assert storage.visits_since == [] and storage.typed_since == []
    assert profile.log == ["links"]

@pytest.mark.parametrize("kind", WHOLE_PERIOD_KINDS)
@pytest.mark.parametrize("period", [HOUR, DAY, WEEK, MONTH])
def test_a_limited_period_refuses_the_kinds_that_have_no_range_and_does_nothing(kind, period):
    profile, storage = FakeProfile(), FakeStorage()
    with pytest.raises(ValueError):
        DataCleaner(profile, storage).clear((HISTORY, SEARCHES, kind), period, now=NOW)
    assert touched(profile, storage) == set()
    assert profile.log == []

def test_an_unknown_kind_is_refused_and_nothing_runs():
    profile, storage = FakeProfile(), FakeStorage()
    with pytest.raises(ValueError):
        DataCleaner(profile, storage).clear((HISTORY, "downloads"))
    assert touched(profile, storage) == set()

def test_an_unknown_period_is_refused_by_the_cleaner_and_nothing_runs():
    profile, storage = FakeProfile(), FakeStorage()
    with pytest.raises(ValueError):
        DataCleaner(profile, storage).clear((HISTORY,), "year")
    assert touched(profile, storage) == set()

def test_nothing_chosen_does_nothing():
    profile, storage = FakeProfile(), FakeStorage()
    assert DataCleaner(profile, storage).clear(()) == []
    assert DataCleaner(profile, storage).clear((), HOUR, now=NOW) == []
    assert touched(profile, storage) == set() and profile.log == []

def test_the_kinds_may_come_in_any_order_any_container_and_repeated():
    for chosen in ((CACHE, HISTORY), [CACHE, HISTORY, CACHE], {HISTORY, CACHE}, iter((CACHE, HISTORY))):
        profile, storage = FakeProfile(), FakeStorage()
        assert DataCleaner(profile, storage).clear(chosen) == []
        assert touched(profile, storage) == {HISTORY, CACHE}
        assert storage.cleared == 1 and profile.log.count("cache") == 1

def test_the_failures_of_the_chosen_kinds_follow_the_cleaning_order_whatever_the_order_asked():
    profile = FakeProfile(failing="cache")
    storage = FakeStorage(error=sqlite3.Error())
    assert DataCleaner(profile, storage).clear((CACHE, HISTORY)) == [HISTORY, CACHE]

def test_a_kind_that_was_not_chosen_is_not_reported_even_if_it_would_fail():
    profile = FakeProfile(failing="cache")
    storage = FakeStorage(error=sqlite3.Error(), typed_error=sqlite3.Error())
    assert DataCleaner(profile, storage).clear((COOKIES, PERMISSIONS)) == []

def test_a_failing_limited_history_is_reported_and_the_searches_still_run():
    storage = FakeStorage(error=sqlite3.OperationalError("database is locked"))
    assert DataCleaner(FakeProfile(), storage).clear((HISTORY, SEARCHES), HOUR, now=NOW) == [HISTORY]
    assert storage.typed_since == [NOW - 3600]

def test_forgetting_the_visited_links_failing_is_reported_as_the_history():
    profile = FakeProfile(failing="forgot")
    storage = FakeStorage(forgotten=["https://a.com/"])
    assert DataCleaner(profile, storage).clear((HISTORY, SEARCHES), HOUR, now=NOW) == [HISTORY]
    assert storage.typed_since == [NOW - 3600]

def test_failing_limited_searches_are_reported_and_the_history_still_runs():
    storage = FakeStorage(typed_error=sqlite3.OperationalError("database is locked"), forgotten=["https://a.com/"])
    profile = FakeProfile()
    assert DataCleaner(profile, storage).clear((HISTORY, SEARCHES), DAY, now=NOW) == [SEARCHES]
    assert storage.visits_since == [NOW - 86_400]
    assert profile.forgotten == ["https://a.com/"]

def test_a_period_cleaning_with_a_real_storage_keeps_the_older_entries_and_the_rest():
    storage = Storage()
    storage.add_visit("https://old.com/", "old", when=NOW - 7200)
    storage.add_visit("https://both.com/", "both-old", when=NOW - 7200)
    storage.add_visit("https://both.com/", "both-new", when=NOW - 60)
    storage.add_visit("https://new.com/", "new", when=NOW - 30)
    storage.add_typed("antiga", when=NOW - 7200)
    storage.add_typed("recente", when=NOW - 30)
    storage.add_bookmark("https://new.com/", "new", when=NOW - 30)
    profile = FakeProfile()
    assert DataCleaner(profile, storage).clear((HISTORY, SEARCHES), HOUR, now=NOW) == []
    assert sorted(v.title for v in storage.visits()) == ["both-old", "old"]
    assert storage.typed() == ["antiga"]
    assert [b.url for b in storage.bookmarks()] == ["https://new.com/"]
    assert profile.forgotten == ["https://new.com/"]
    storage.close()

def test_the_entry_exactly_at_the_start_of_the_period_is_cleaned():
    storage = Storage()
    storage.add_visit("https://edge.com/", "edge", when=NOW - 3600)
    storage.add_visit("https://older.com/", "older", when=NOW - 3601)
    storage.add_typed("edge", when=NOW - 3600)
    storage.add_typed("older", when=NOW - 3601)
    assert DataCleaner(FakeProfile(), storage).clear((HISTORY, SEARCHES), HOUR, now=NOW) == []
    assert [v.title for v in storage.visits()] == ["older"]
    assert storage.typed() == ["older"]
    storage.close()

@pytest.fixture
def real(app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    site = tmp_path / "www"
    site.mkdir()
    (site / "big.js").write_text("//" + "y" * 300_000, encoding="utf-8")
    (site / "page.html").write_text("<title>page</title><script src='big.js'></script>", encoding="utf-8")
    server, port = serve_directory(site)
    profile = create_normal_profile()
    page = QWebEnginePage(profile)
    page.load(QUrl(f"http://localhost:{port}/page.html"))
    assert wait_until(lambda: page.title() == "page")
    QTest.qWait(1500)
    yield profile, page, port, tmp_path
    delete_qobject(page)
    QTest.qWait(200)
    delete_qobject(profile)
    server.shutdown()

def cache_bytes(root) -> int:
    return sum(path.stat().st_size for path in (root / "cache").rglob("*") if path.is_file())

def test_cleaning_a_real_profile_removes_cookies_permissions_cache_and_history(real):
    profile, page, port, root = real
    url = QUrl(f"http://localhost:{port}/")
    cookie = QNetworkCookie(b"k", b"v")
    cookie.setPath("/")
    cookie.setDomain("localhost")
    profile.cookieStore().setCookie(cookie, url)
    profile.queryPermission(url, QWebEnginePermission.PermissionType.Notifications).grant()
    profile.queryPermission(url, QWebEnginePermission.PermissionType.Geolocation).deny()
    storage = Storage()
    storage.add_visit(url.toString(), "page")
    assert wait_until(lambda: run_js(page, "document.cookie") == "k=v")
    assert len(profile.listAllPermissions()) == 2
    assert wait_until(lambda: cache_bytes(root) > 100_000)
    before = cache_bytes(root)

    assert DataCleaner(profile, storage).clear() == []

    assert wait_until(lambda: run_js(page, "document.cookie") == "")
    assert profile.listAllPermissions() == []
    assert storage.visits() == []
    assert wait_until(lambda: cache_bytes(root) < before / 2)
    storage.close()

def test_cleaned_permissions_ask_again(real):
    profile, page, port, root = real
    url = QUrl(f"http://localhost:{port}/")
    kind = QWebEnginePermission.PermissionType.Notifications
    profile.queryPermission(url, kind).grant()
    assert profile.queryPermission(url, kind).state() == QWebEnginePermission.State.Granted
    assert DataCleaner(profile, Storage()).clear() == []
    assert profile.queryPermission(url, kind).state() == QWebEnginePermission.State.Ask

def test_cleaning_only_the_cookies_of_a_real_profile_keeps_the_rest(real):
    profile, page, port, root = real
    url = QUrl(f"http://localhost:{port}/")
    cookie = QNetworkCookie(b"k", b"v")
    cookie.setPath("/")
    cookie.setDomain("localhost")
    profile.cookieStore().setCookie(cookie, url)
    profile.queryPermission(url, QWebEnginePermission.PermissionType.Notifications).grant()
    storage = Storage()
    storage.add_visit(url.toString(), "page")
    storage.add_typed("algo")
    assert wait_until(lambda: run_js(page, "document.cookie") == "k=v")
    assert wait_until(lambda: cache_bytes(root) > 100_000)
    before = cache_bytes(root)

    assert DataCleaner(profile, storage).clear((COOKIES,)) == []

    assert wait_until(lambda: run_js(page, "document.cookie") == "")
    assert len(profile.listAllPermissions()) == 1
    assert len(storage.visits()) == 1 and storage.typed() == ["algo"]
    QTest.qWait(500)
    assert cache_bytes(root) >= before * 0.9
    storage.close()

def test_a_limited_period_on_a_real_profile_keeps_cookies_permissions_and_cache(real):
    profile, page, port, root = real
    url = QUrl(f"http://localhost:{port}/")
    cookie = QNetworkCookie(b"k", b"v")
    cookie.setPath("/")
    cookie.setDomain("localhost")
    profile.cookieStore().setCookie(cookie, url)
    profile.queryPermission(url, QWebEnginePermission.PermissionType.Geolocation).deny()
    storage = Storage()
    storage.add_visit(url.toString(), "page")
    storage.add_typed("algo")
    assert wait_until(lambda: run_js(page, "document.cookie") == "k=v")
    assert wait_until(lambda: cache_bytes(root) > 100_000)
    before = cache_bytes(root)

    assert DataCleaner(profile, storage).clear((HISTORY, SEARCHES), HOUR) == []

    assert storage.visits() == [] and storage.typed() == []
    assert run_js(page, "document.cookie") == "k=v"
    assert len(profile.listAllPermissions()) == 1
    QTest.qWait(500)
    assert cache_bytes(root) >= before * 0.9
    storage.close()
