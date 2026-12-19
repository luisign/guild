import pytest
from guild.utils.url_utils import DEFAULT_SEARCH_URL, build_search_url, is_saveable_url, resolve_input

@pytest.mark.parametrize(
    "typed, expected",
    [
        ("exemplo.com", "https://exemplo.com"),
        ("exemplo.com/caminho?x=1", "https://exemplo.com/caminho?x=1"),
        ("sub.exemplo.com.br", "https://sub.exemplo.com.br"),
        ("exemplo.com:8080", "https://exemplo.com:8080"),
        ("  exemplo.com  ", "https://exemplo.com"),
        ("https://exemplo.com", "https://exemplo.com"),
        ("http://exemplo.com/a?b=1", "http://exemplo.com/a?b=1"),
        ("HTTPS://Exemplo.com", "https://Exemplo.com"),
        ("file:///tmp/a.html", "file:///tmp/a.html"),
        ("about:blank", "about:blank"),
        ("localhost", "http://localhost"),
        ("localhost:8000", "http://localhost:8000"),
        ("localhost:8000/admin", "http://localhost:8000/admin"),
        ("192.168.0.1", "http://192.168.0.1"),
        ("192.168.0.1:3000", "http://192.168.0.1:3000"),
        ("[::1]:8080", "http://[::1]:8080"),
        ("meuservidor:8080", "http://meuservidor:8080"),
    ],
)
def test_addresses(typed, expected):
    assert resolve_input(typed) == expected

@pytest.mark.parametrize("typed", ["", "   ", "\n"])
def test_empty_input_returns_none(typed):
    assert resolve_input(typed) is None

@pytest.mark.parametrize(
    "typed",
    [
        "python",
        "como fazer pão",
        "exemplo.com espaço",
        "joao@exemplo.com",
        "javascript:alert(1)",
        "data:text/html,<h1>oi</h1>",
        "ftp://exemplo.com/x",
        "mailto:joao@exemplo.com",
        "http://",
        "file://",
        "1.2.3",
        "exemplo.c",
        "localhost:99999",
        "meuservidor",
    ],
)
def test_everything_else_becomes_a_search(typed):
    assert resolve_input(typed) == build_search_url(typed)

def test_search_url_is_encoded():
    assert resolve_input("como fazer pão") == DEFAULT_SEARCH_URL.replace(
        "{query}", "como+fazer+p%C3%A3o"
    )

def test_custom_search_template():
    template = "https://www.google.com/search?q={query}"
    assert resolve_input("guild browser", template) == (
        "https://www.google.com/search?q=guild+browser"
    )

@pytest.mark.parametrize(
    "url",
    ["https://exemplo.com/a?b=1#c", "http://exemplo.com", "file:///tmp/a.html", "HTTPS://EXEMPLO.COM"],
)
def test_web_and_file_addresses_can_be_saved(url):
    assert is_saveable_url(url)

@pytest.mark.parametrize(
    "url",
    ["about:blank", "", "chrome-error://chromewebdata/", "data:text/html,oi", "javascript:alert(1)", "view-source:https://a.com", "ftp://a.com", "http://[::1"],
)
def test_internal_and_exotic_addresses_cannot_be_saved(url):
    assert not is_saveable_url(url)
