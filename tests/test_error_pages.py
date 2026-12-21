import pytest
from guild.i18n import tr
from guild.ui.error_pages import (
    certificate_error_message,
    network_error_message,
    render_certificate_error,
    render_network_error,
)

def test_network_message_by_code():
    title, _ = network_error_message("net::ERR_CONNECTION_REFUSED")
    assert title == "O site recusou a conexão"
    title, _ = network_error_message("net::ERR_NAME_NOT_RESOLVED")
    assert "encontrar" in title

def test_unknown_network_code_gets_generic_message():
    title, text = network_error_message("net::ERR_ALGO_NOVO")
    assert title == "Não foi possível carregar a página"
    assert text

def test_certificate_message_by_code():
    assert "expirou" in certificate_error_message("net::ERR_CERT_DATE_INVALID")
    assert "autoridade" in certificate_error_message("net::ERR_CERT_AUTHORITY_INVALID")
    assert certificate_error_message("net::ERR_CERT_NOVO")  # genérica

def test_certificate_page_offers_no_way_to_proceed():
    html = render_certificate_error("https://exemplo.com/", "net::ERR_CERT_DATE_INVALID").lower()
    assert tr("error.cert.title").lower() in html
    for forbidden in ("<a ", "<button", "<input", "<script", "prosseguir", "continuar"):
        assert forbidden not in html

def test_untrusted_text_is_escaped():
    evil = 'https://x.com/"><script>alert(1)</script>'
    for html in (
        render_certificate_error(evil, "net::ERR_CERT<b>"),
        render_network_error(evil, "net::ERR_X<img src=x>"),
    ):
        assert "<script>alert" not in html
        assert "<img src=x>" not in html
        assert "&lt;script&gt;" in html

def test_network_page_mentions_retry():
    assert "F5" in render_network_error("http://localhost:1/", "net::ERR_CONNECTION_REFUSED")

@pytest.mark.parametrize(
    ("code", "title"),
    [
        ("ERR_CONNECTION_RESET", "A conexão foi interrompida"),
        ("ERR_CONNECTION_CLOSED", "A conexão foi interrompida"),
        ("ERR_CONNECTION_TIMED_OUT", "O site demorou demais para responder"),
        ("ERR_TIMED_OUT", "O site demorou demais para responder"),
        ("ERR_INTERNET_DISCONNECTED", "Sem conexão com a internet"),
        ("ERR_NETWORK_CHANGED", "A conexão mudou durante o carregamento"),
        ("ERR_NAME_NOT_RESOLVED", "Não foi possível encontrar o site"),
        ("ERR_CONNECTION_REFUSED", "O site recusou a conexão"),
        ("ERR_QUALQUER_OUTRO", "Não foi possível carregar a página"),
    ],
)
def test_every_network_code_has_its_own_title(code, title):
    assert network_error_message(f"net::{code}")[0] == title

@pytest.mark.parametrize(
    ("code", "fragment"),
    [
        ("ERR_CERT_AUTHORITY_INVALID", "autoridade confiável"),
        ("ERR_CERT_DATE_INVALID", "expirou"),
        ("ERR_CERT_COMMON_NAME_INVALID", "outro endereço"),
        ("ERR_CERT_REVOKED", "revogado"),
        ("ERR_CERT_WEAK_SIGNATURE_ALGORITHM", "fraca"),
        ("ERR_CERT_OUTRO", "não pôde ser validado"),
    ],
)
def test_every_certificate_code_has_its_own_message(code, fragment):
    assert fragment in certificate_error_message(f"net::{code}")
