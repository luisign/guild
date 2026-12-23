import sqlite3
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtCore import QUrl
from PySide6.QtNetwork import QNetworkCookie
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEnginePermission
from shiboken6 import delete as delete_qobject
from guild.core.data_cleaner import CACHE, COOKIES, HISTORY, PERMISSIONS, SEARCHES, DataCleaner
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

    def _step(self, name):
        if self.failing == name:
            raise RuntimeError(name)
        self.log.append(name)

    def clearAllVisitedLinks(self):
        self._step("links")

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
    def __init__(self, error=None, typed_error=None):
        self.error = error
        self.typed_error = typed_error
        self.cleared = 0
        self.typed_cleared = 0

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
