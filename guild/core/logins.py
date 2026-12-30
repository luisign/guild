from __future__ import annotations
from dataclasses import dataclass
from urllib.parse import urlsplit
from guild.utils.constants import APP_NAME

MAX_USERNAME = 256
MAX_PASSWORD = 1024

_DEFAULT_PORTS = {"http": 80, "https": 443}
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")

@dataclass(frozen=True)
class Login:
    id: int
    origin: str
    username: str
    saved_at: int

class VaultError(Exception):
    pass

def _is_local(host: str) -> bool:
    return host in _LOCAL_HOSTS or host.endswith(".localhost")

def origin_of(url: str) -> str | None:
    try:
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        host = parts.hostname
        port = parts.port
    except ValueError:
        return None
    if not host or scheme not in _DEFAULT_PORTS:
        return None
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return None
    if scheme == "http" and not _is_local(host):
        return None
    if ":" in host:
        host = f"[{host}]"
    suffix = "" if port is None or port == _DEFAULT_PORTS[scheme] else f":{port}"
    return f"{scheme}://{host}{suffix}"

def site_of(origin: str) -> str:
    return origin.partition("://")[2]

def acceptable(username: str, password: str) -> bool:
    return 0 < len(username) <= MAX_USERNAME and 0 < len(password) <= MAX_PASSWORD

def service_of(origin: str) -> str:
    return f"{APP_NAME} {origin}"

class Vault:
    available = True

    def __init__(self, backend):
        self._backend = backend

    def store(self, origin: str, username: str, password: str) -> None:
        try:
            self._backend.set_password(service_of(origin), username, password)
        except Exception as error:
            raise VaultError(str(error)) from error

    def read(self, origin: str, username: str) -> str | None:
        try:
            return self._backend.get_password(service_of(origin), username)
        except Exception as error:
            raise VaultError(str(error)) from error

    def delete(self, origin: str, username: str) -> None:
        service = service_of(origin)
        try:
            if self._backend.get_password(service, username) is None:
                return
            self._backend.delete_password(service, username)
        except Exception as error:
            raise VaultError(str(error)) from error

class UnavailableVault:
    available = False

    def store(self, origin: str, username: str, password: str) -> None:
        raise VaultError("Chaveiro indisponível")

    def read(self, origin: str, username: str) -> str | None:
        raise VaultError("Chaveiro indisponível")

    def delete(self, origin: str, username: str) -> None:
        raise VaultError("Chaveiro indisponível")

def _viable(candidate) -> bool:
    try:
        return bool(candidate.viable)
    except Exception:
        return False

def _backend_classes() -> list:
    classes = []
    try:
        from keyring.backends import SecretService
        classes.append(SecretService.Keyring)
    except Exception:
        pass
    try:
        from keyring.backends import kwallet
        classes.append(kwallet.DBusKeyring)
    except Exception:
        pass
    return classes

def system_vault() -> Vault | UnavailableVault:
    for backend in _backend_classes():
        if not _viable(backend):
            continue
        try:
            return Vault(backend())
        except Exception:
            continue
    return UnavailableVault()
