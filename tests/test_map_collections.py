import pytest

from guild.core.map_collections import (
    MAX_COLLECTIONS,
    MAX_NAME_LENGTH,
    InvalidCollectionName,
    clean_name,
    comparable_url,
    name_key,
    validate_name,
)

def test_the_limits_are_five_collections_and_sixty_characters():
    assert MAX_COLLECTIONS == 5
    assert MAX_NAME_LENGTH == 60

def test_names_are_trimmed_and_inner_spaces_collapsed():
    assert clean_name("  Pesquisa \t  TCC \n") == "Pesquisa TCC"

def test_names_that_differ_only_by_case_accents_or_spacing_share_a_key():
    assert name_key("Pesquisa TCC") == name_key("  pesquisa   tcc ")
    assert name_key("Coleção") == name_key("COLECAO")
    assert name_key("São Paulo") == name_key("sao paulo")

def test_different_names_have_different_keys():
    assert name_key("Pesquisa A") != name_key("Pesquisa B")
    assert name_key("ab") != name_key("a b")

def test_a_valid_name_is_returned_cleaned():
    assert validate_name("  Meu   mapa ") == "Meu mapa"

@pytest.mark.parametrize("name", ["", "   ", "\n\t"])
def test_an_empty_name_is_refused(name):
    with pytest.raises(InvalidCollectionName):
        validate_name(name)

def test_a_name_of_exactly_the_limit_is_accepted_and_one_more_is_refused():
    assert validate_name("a" * MAX_NAME_LENGTH) == "a" * MAX_NAME_LENGTH
    with pytest.raises(InvalidCollectionName):
        validate_name("a" * (MAX_NAME_LENGTH + 1))

def test_the_length_limit_counts_the_cleaned_name():
    padded = "  " + "a" * MAX_NAME_LENGTH + "  "
    assert validate_name(padded) == "a" * MAX_NAME_LENGTH

@pytest.mark.parametrize(
    "a, b",
    [
        ("https://a.com/x", "https://a.com/x/"),
        ("https://a.com/x#top", "https://a.com/x"),
        ("HTTPS://A.COM/x", "https://a.com/x"),
        ("https://a.com", "https://a.com/"),
    ],
)
def test_urls_that_only_differ_in_fragment_case_or_trailing_slash_compare_equal(a, b):
    assert comparable_url(a) == comparable_url(b)

@pytest.mark.parametrize(
    "a, b",
    [
        ("https://a.com/x", "https://a.com/y"),
        ("https://a.com/x?q=1", "https://a.com/x?q=2"),
        ("https://a.com/x", "https://b.com/x"),
        ("https://a.com/x", "http://a.com/x"),
    ],
)
def test_urls_that_really_differ_compare_different(a, b):
    assert comparable_url(a) != comparable_url(b)

def test_the_blank_url_is_kept_as_it_is():
    assert comparable_url("about:blank") == "about:blank"
    assert comparable_url("") == ""

def test_an_unparseable_url_is_returned_untouched():
    assert comparable_url("http://[::1") == "http://[::1"
