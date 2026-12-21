import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from PySide6.QtWebEngineCore import QWebEngineProfile
from guild.core import paths
from guild.ui.browser_profile import PROFILE_NAME, create_normal_profile

@pytest.fixture
def xdg(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    return tmp_path

def test_the_normal_profile_is_persistent_and_uses_the_xdg_folders(app, xdg):
    profile = create_normal_profile()
    try:
        assert not profile.isOffTheRecord()
        assert profile.storageName() == PROFILE_NAME == "guild"
        assert profile.persistentStoragePath() == str(xdg / "data" / "guild" / "profile")
        assert profile.cachePath() == str(xdg / "cache" / "guild" / "http")
        assert profile.persistentCookiesPolicy() == QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
        assert profile.httpCacheType() == QWebEngineProfile.HttpCacheType.DiskHttpCache
    finally:
        profile.deleteLater()

def test_creating_the_profile_creates_the_folders(app, xdg):
    assert not (xdg / "data").exists()
    profile = create_normal_profile()
    try:
        assert paths.profile_storage_dir().is_dir() and paths.profile_cache_dir().is_dir()
    finally:
        profile.deleteLater()

def test_the_private_profile_is_off_the_record_and_keeps_everything_in_memory(app):
    from guild.ui.browser_profile import create_private_profile

    profile = create_private_profile()
    try:
        assert profile.isOffTheRecord()
        assert profile.storageName() == ""
        assert profile.persistentCookiesPolicy() == QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies
        assert profile.httpCacheType() == QWebEngineProfile.HttpCacheType.MemoryHttpCache
    finally:
        profile.deleteLater()

def test_creating_a_private_profile_creates_no_folders(app, xdg):
    from guild.ui.browser_profile import create_private_profile

    profile = create_private_profile()
    try:
        assert not (xdg / "data").exists()
        assert not (xdg / "cache").exists()
        assert not (xdg / "config").exists()
    finally:
        profile.deleteLater()

def test_every_private_profile_is_its_own_session(app):
    from guild.ui.browser_profile import create_private_profile

    first, second = create_private_profile(), create_private_profile()
    try:
        assert first is not second
        assert first.cookieStore() is not second.cookieStore()
    finally:
        first.deleteLater()
        second.deleteLater()

@pytest.mark.parametrize(
    ("code", "header"),
    [
        ("pt-BR", "pt-BR,pt;q=0.9,en;q=0.8"),
        ("en", "en-US,en;q=0.9"),
        ("es", "es-ES,es;q=0.9,en;q=0.8"),
    ],
)
def test_both_profiles_announce_the_language_to_websites(app, xdg, code, header):
    from guild import i18n
    from guild.ui.browser_profile import create_private_profile

    i18n.set_language(code)
    normal, private = create_normal_profile(), create_private_profile()
    try:
        assert normal.httpAcceptLanguage() == header
        assert private.httpAcceptLanguage() == header
    finally:
        normal.deleteLater()
        private.deleteLater()
