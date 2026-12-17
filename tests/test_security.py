import pytest

from guild.utils.security import ERROR, INSECURE, NEUTRAL, SECURE, security_state

@pytest.mark.parametrize(
    "scheme, expected",
    [
        ("https", SECURE),
        ("HTTPS", SECURE),
        ("http", INSECURE),
        ("file", NEUTRAL),
        ("about", NEUTRAL),
        ("", NEUTRAL),
        ("data", NEUTRAL),
    ],
)
def test_by_scheme(scheme, expected):
    assert security_state(scheme) == expected

def test_rejected_certificate_wins_over_scheme():
    assert security_state("https", certificate_rejected=True) == ERROR

def test_failed_load_is_neutral_even_for_http():
    assert security_state("http", load_failed=True) == NEUTRAL
