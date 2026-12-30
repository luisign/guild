import pytest

from guild.core import logins
from guild.core.logins import (
    MAX_PASSWORD,
    MAX_USERNAME,
    UnavailableVault,
    Vault,
    VaultError,
    acceptable,
    origin_of,
    service_of,
    site_of,
    system_vault,
)

class FakeBackend:
    def __init__(self):
        self.data = {}
        self.calls = []

    def set_password(self, service, username, password):
        self.calls.append(("set", service, username))
        self.data[(service, username)] = password

    def get_password(self, service, username):
        self.calls.append(("get", service, username))
        return self.data.get((service, username))

class DeletingBackend(FakeBackend):
    def delete_password(self, service, username):
        self.calls.append(("delete", service, username))
        del self.data[(service, username)]

class BrokenBackend:
    def set_password(self, service, username, password):
        raise RuntimeError("trancado")

    def delete_password(self, service, username):
        raise RuntimeError("trancado")

    def get_password(self, service, username):
        raise RuntimeError("trancado")

@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://example.com/login", "https://example.com"),
        ("https://example.com:443/", "https://example.com"),
        ("https://example.com:8443/x?y=1#z", "https://example.com:8443"),
        ("https://EXAMPLE.com/", "https://example.com"),
        ("https://user:secret@example.com/", "https://example.com"),
        ("https://sub.example.com./", "https://sub.example.com."),
        ("https://[2001:db8::1]/", "https://[2001:db8::1]"),
        ("https://[2001:db8::1]:8443/", "https://[2001:db8::1]:8443"),
        ("https://192.168.0.5/", "https://192.168.0.5"),
        ("http://localhost:8000/", "http://localhost:8000"),
        ("http://localhost/", "http://localhost"),
        ("http://localhost:80/", "http://localhost"),
        ("http://127.0.0.1:5000/a", "http://127.0.0.1:5000"),
        ("http://[::1]:5000/", "http://[::1]:5000"),
        ("http://app.localhost:3000/", "http://app.localhost:3000"),
        ("https://xn--bcher-kva.example/", "https://xn--bcher-kva.example"),
        ("https://bücher.example/", "https://xn--bcher-kva.example"),
    ],
)
def test_the_origin_is_scheme_host_and_non_default_port(url, expected):
    assert origin_of(url) == expected

@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/login",
        "http://example.com:443/",
        "http://192.168.0.5/",
        "http://localhost.example.com/",
        "http://notlocalhost/",
        "http://evil-localhost/",
        "ftp://example.com/",
        "file:///tmp/login.html",
        "about:blank",
        "view-source:https://example.com/",
        "javascript:alert(1)",
        "data:text/html,<form>",
        "blob:https://example.com/abc",
        "https://",
        "https:///path",
        "",
        "not a url",
        "https://example.com:99999/",
        "https://example.com:abc/",
    ],
)
def test_only_https_sites_and_local_development_servers_have_an_origin(url):
    assert origin_of(url) is None

def test_a_host_that_cannot_be_encoded_has_no_origin():
    assert origin_of("https://" + "a" * 70 + "ü.example/") is None

def test_the_site_shown_to_the_user_has_no_scheme():
    assert site_of("https://example.com") == "example.com"
    assert site_of("https://example.com:8443") == "example.com:8443"
    assert site_of("http://localhost:8000") == "localhost:8000"

def test_a_login_needs_a_username_and_a_password_within_the_limits():
    assert acceptable("alice", "s3cret")
    assert not acceptable("", "s3cret")
    assert not acceptable("alice", "")
    assert acceptable("a" * MAX_USERNAME, "p")
    assert not acceptable("a" * (MAX_USERNAME + 1), "p")
    assert acceptable("a", "p" * MAX_PASSWORD)
    assert not acceptable("a", "p" * (MAX_PASSWORD + 1))

def test_the_service_name_carries_the_app_and_the_origin():
    assert service_of("https://example.com") == "Guild https://example.com"

def test_the_vault_stores_and_reads_through_the_backend_by_origin_and_username():
    backend = FakeBackend()
    vault = Vault(backend)
    assert vault.available is True
    vault.store("https://a.com", "alice", "one")
    vault.store("https://b.com", "alice", "two")
    vault.store("https://a.com", "bob", "three")
    assert vault.read("https://a.com", "alice") == "one"
    assert vault.read("https://b.com", "alice") == "two"
    assert vault.read("https://a.com", "bob") == "three"
    assert vault.read("https://c.com", "alice") is None
    assert ("set", "Guild https://a.com", "alice") in backend.calls

def test_storing_again_replaces_the_password():
    vault = Vault(FakeBackend())
    vault.store("https://a.com", "alice", "old")
    vault.store("https://a.com", "alice", "new")
    assert vault.read("https://a.com", "alice") == "new"

def test_a_backend_failure_becomes_a_vault_error():
    vault = Vault(BrokenBackend())
    with pytest.raises(VaultError) as stored:
        vault.store("https://a.com", "alice", "x")
    assert isinstance(stored.value.__cause__, RuntimeError)
    with pytest.raises(VaultError) as read:
        vault.read("https://a.com", "alice")
    assert "trancado" in str(read.value)

def test_the_unavailable_vault_refuses_everything():
    vault = UnavailableVault()
    assert vault.available is False
    with pytest.raises(VaultError):
        vault.store("https://a.com", "alice", "x")
    with pytest.raises(VaultError):
        vault.read("https://a.com", "alice")

class Viable:
    viable = True

    def __init__(self):
        self.created = True

class NotViable:
    viable = False

class ExplodingMeta(type):
    @property
    def viable(cls):
        raise RuntimeError("sem barramento")

class Exploding(metaclass=ExplodingMeta):
    pass

class ExplodingOnCreate:
    viable = True

    def __init__(self):
        raise RuntimeError("não abriu")

def test_the_first_viable_backend_is_used(monkeypatch):
    monkeypatch.setattr(logins, "_backend_classes", lambda: [NotViable, Viable, ExplodingOnCreate])
    vault = system_vault()
    assert isinstance(vault, Vault) and isinstance(vault._backend, Viable)

def test_backends_that_fail_to_start_are_skipped(monkeypatch):
    monkeypatch.setattr(logins, "_backend_classes", lambda: [ExplodingOnCreate, Viable])
    assert isinstance(system_vault()._backend, Viable)

def test_without_a_viable_backend_the_vault_is_unavailable(monkeypatch):
    monkeypatch.setattr(logins, "_backend_classes", lambda: [NotViable, Exploding, ExplodingOnCreate])
    assert isinstance(system_vault(), UnavailableVault)
    monkeypatch.setattr(logins, "_backend_classes", lambda: [])
    assert isinstance(system_vault(), UnavailableVault)

def test_only_secure_system_keyrings_are_ever_considered():
    allowed = {"keyring.backends.SecretService", "keyring.backends.kwallet"}
    classes = logins._backend_classes()
    assert classes
    assert {backend.__module__ for backend in classes} <= allowed

def test_a_missing_keyring_package_leaves_the_vault_unavailable(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def refuse(name, *args, **kwargs):
        if name.startswith("keyring"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse)
    assert logins._backend_classes() == []
    assert isinstance(system_vault(), UnavailableVault)

def test_a_saved_password_can_be_deleted_from_the_vault():
    backend = DeletingBackend()
    vault = Vault(backend)
    vault.store("https://a.com", "alice", "one")
    vault.store("https://a.com", "bob", "two")
    vault.delete("https://a.com", "alice")
    assert vault.read("https://a.com", "alice") is None
    assert vault.read("https://a.com", "bob") == "two"
    assert ("delete", "Guild https://a.com", "alice") in backend.calls
    assert ("delete", "Guild https://a.com", "bob") not in backend.calls

def test_deleting_a_password_that_is_already_gone_is_not_an_error_and_does_not_ask_the_backend_to_delete():
    backend = DeletingBackend()
    Vault(backend).delete("https://a.com", "alice")
    assert [call[0] for call in backend.calls] == ["get"]

def test_a_vault_that_fails_while_deleting_raises_a_vault_error():
    with pytest.raises(VaultError):
        Vault(BrokenBackend()).delete("https://a.com", "alice")

def test_a_backend_that_fails_only_on_the_delete_raises_a_vault_error():
    backend = DeletingBackend()
    backend.data[("Guild https://a.com", "alice")] = "one"
    backend.delete_password = lambda service, username: (_ for _ in ()).throw(RuntimeError("negado"))
    with pytest.raises(VaultError):
        Vault(backend).delete("https://a.com", "alice")
    assert backend.data[("Guild https://a.com", "alice")] == "one"

def test_the_unavailable_vault_cannot_delete():
    with pytest.raises(VaultError):
        UnavailableVault().delete("https://a.com", "alice")
