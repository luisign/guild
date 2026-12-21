from __future__ import annotations
from PySide6.QtCore import QObject
from PySide6.QtWebEngineCore import QWebEngineProfile
from guild import i18n
from guild.core import paths
from guild.utils.constants import DESKTOP_ID

PROFILE_NAME = DESKTOP_ID

def create_normal_profile(parent: QObject | None = None) -> QWebEngineProfile:
    paths.ensure_dirs()
    profile = QWebEngineProfile(PROFILE_NAME, parent)
    profile.setPersistentStoragePath(str(paths.profile_storage_dir()))
    profile.setCachePath(str(paths.profile_cache_dir()))
    profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
    profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.DiskHttpCache)
    profile.setPersistentPermissionsPolicy(QWebEngineProfile.PersistentPermissionsPolicy.StoreOnDisk)
    profile.setHttpAcceptLanguage(i18n.accept_language())
    return profile

def create_private_profile(parent: QObject | None = None) -> QWebEngineProfile:
    profile = QWebEngineProfile(parent)
    profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies)
    profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
    profile.setPersistentPermissionsPolicy(QWebEngineProfile.PersistentPermissionsPolicy.StoreInMemory)
    profile.setHttpAcceptLanguage(i18n.accept_language())
    return profile
