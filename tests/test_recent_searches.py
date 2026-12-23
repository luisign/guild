import pytest

from guild.core.recent_searches import MAX_LENGTH, SHOWN, entry_key, is_recordable, query_key, suggest

def test_the_list_shows_at_most_five():
    assert SHOWN == 5

@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("Google.COM", "google.com"),
        ("https://www.google.com", "google.com"),
        ("http://google.com", "google.com"),
        ("HTTPS://WWW.Google.com/", "google.com/"),
        ("www.google.com", "google.com"),
        ("Notícias   de  HOJE", "noticias de hoje"),
        ("  gatos pretos  ", "gatos pretos"),
        ("Ação", "acao"),
        ("ftp://exemplo.com", "ftp://exemplo.com"),
        ("wwwexemplo.com", "wwwexemplo.com"),
        ("pesquisar www.google.com", "pesquisar www.google.com"),
    ],
)
def test_entries_are_compared_without_case_accents_scheme_or_www(text, key):
    assert entry_key(text) == key

def test_a_query_keeps_one_trailing_space_so_that_a_finished_word_can_be_matched():
    assert query_key("new ") == "new "
    assert query_key("new   ") == "new "
    assert query_key("  new") == "new"
    assert query_key("https://") == ""
    assert query_key("www.") == ""

def test_typing_a_prefix_finds_the_site_typed_before():
    assert suggest(["google.com", "python.org"], "go") == ["google.com"]

def test_the_match_ignores_case_accents_scheme_and_www_on_both_sides():
    entries = ["https://www.Google.com", "Notícias de hoje"]
    assert suggest(entries, "GOO") == ["https://www.Google.com"]
    assert suggest(entries, "www.goo") == ["https://www.Google.com"]
    assert suggest(entries, "https://goo") == ["https://www.Google.com"]
    assert suggest(entries, "noticias") == ["Notícias de hoje"]
    assert suggest(entries, "NOTÍCIAS") == ["Notícias de hoje"]

def test_a_single_word_entry_only_matches_from_its_start():
    entries = ["example.com", "mycompany.com", "gato"]
    assert suggest(entries, "co") == []
    assert suggest(entries, "com") == []
    assert suggest(entries, "ample") == []
    assert suggest(entries, "ga") == ["gato"]

def test_an_address_never_matches_from_the_middle_even_with_paths():
    entries = ["github.com/luisign/guild", "python.org/docs"]
    assert suggest(entries, "luisign") == []
    assert suggest(entries, "docs") == []
    assert suggest(entries, "github.com/lu") == ["github.com/luisign/guild"]

def test_a_multi_word_search_also_matches_from_the_start_of_any_of_its_words():
    entries = ["gatos pretos", "receita de bolo"]
    assert suggest(entries, "pre") == ["gatos pretos"]
    assert suggest(entries, "bo") == ["receita de bolo"]
    assert suggest(entries, "de b") == ["receita de bolo"]
    assert suggest(entries, "tos") == []
    assert suggest(entries, "etos") == []

def test_a_query_with_several_words_can_start_at_a_later_word():
    entries = ["new york city", "new jersey"]
    assert suggest(entries, "york ci") == ["new york city"]
    assert suggest(entries, "new y") == ["new york city"]
    assert suggest(entries, "york jersey") == []

def test_a_finished_word_does_not_match_a_longer_word():
    entries = ["newspaper.com", "new york city", "news de hoje"]
    assert suggest(entries, "new ") == ["new york city"]
    assert suggest(entries, "new") == ["newspaper.com", "new york city", "news de hoje"]

def test_matches_from_the_start_come_before_matches_from_a_later_word():
    entries = ["comprar sapato", "pagar conta", "como fazer pao", "contabilidade.com"]
    assert suggest(entries, "con") == ["contabilidade.com", "pagar conta"]
    assert suggest(entries, "co") == ["comprar sapato", "como fazer pao", "contabilidade.com", "pagar conta"]

def test_most_recent_first_is_kept_inside_each_group():
    entries = ["gamma", "gato", "grande casa", "banco grande", "gente"]
    assert suggest(entries, "g") == ["gamma", "gato", "grande casa", "gente", "banco grande"]

def test_at_most_five_are_returned_whatever_the_query():
    entries = [f"gato{n}" for n in range(12)]
    assert suggest(entries, "gato") == entries[:5]
    assert suggest(entries, "") == entries[:5]
    assert suggest(entries, "gato", limit=2) == entries[:2]

def test_the_five_can_come_from_beyond_the_five_most_recent():
    entries = ["python.org", "rust-lang.org", "golang.org", "kernel.org", "gnome.org", "debian.org", "gimp.org"]
    assert suggest(entries, "g") == ["golang.org", "gnome.org", "gimp.org"]

def test_an_empty_query_shows_the_most_recent_ones():
    entries = ["a", "b", "c", "d", "e", "f", "g"]
    assert suggest(entries, "") == ["a", "b", "c", "d", "e"]
    assert suggest(entries, "   ") == ["a", "b", "c", "d", "e"]
    assert suggest(entries, "https://") == ["a", "b", "c", "d", "e"]

def test_variants_of_the_same_site_appear_once_with_the_most_recent_spelling():
    entries = ["https://www.google.com", "Google.com", "google.com", "gatos"]
    assert suggest(entries, "g") == ["https://www.google.com", "gatos"]
    assert suggest(entries, "") == ["https://www.google.com", "gatos"]

def test_an_empty_list_or_no_match_gives_nothing():
    assert suggest([], "go") == []
    assert suggest([], "") == []
    assert suggest(["python.org"], "zzz") == []

def test_entries_that_normalize_to_nothing_are_skipped():
    assert suggest(["https://", "www.", "google.com"], "") == ["google.com"]

def test_a_query_longer_than_any_entry_matches_nothing():
    assert suggest(["go"], "google") == []

def test_the_original_text_is_returned_not_the_normalized_one():
    assert suggest(["Notícias DE Hoje"], "not") == ["Notícias DE Hoje"]

@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("google.com", True),
        ("  gatos  ", True),
        ("", False),
        ("   ", False),
        ("a" * MAX_LENGTH, True),
        ("a" * (MAX_LENGTH + 1), False),
    ],
)
def test_only_reasonable_text_is_recorded(text, expected):
    assert is_recordable(text) is expected
