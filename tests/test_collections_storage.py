import sqlite3
import pytest

from guild.core.map_collections import (
    MAX_COLLECTIONS,
    MAX_NAME_LENGTH,
    Collection,
    CollectionNameTaken,
    CollectionNotFound,
    CollectionsFull,
    CollectionsUnavailable,
    InvalidCollectionName,
)
from guild.core.session import SessionPage, SessionSnapshot
from guild.core.storage import NullStorage, Storage

@pytest.fixture
def db(tmp_path):
    store = Storage(tmp_path / "guild.db")
    yield store
    store.close()

def page(page_id, parent_id=None, url="https://a.com", title="A", x=1.0, y=2.0, order=None):
    return SessionPage(page_id, parent_id, url, title, x, y, page_id if order is None else order)

def snap(*pages, active=None):
    return SessionSnapshot(tuple(pages), active if active is not None else pages[0].page_id)

def three_pages():
    return snap(
        page(1, None, "https://a.com", "A", 0.0, 0.0),
        page(2, 1, "https://b.com", "B", 10.5, -3.25),
        page(3, 1, "https://c.com", "C", -7.0, 8.0),
        active=2,
    )

def test_there_are_no_collections_in_a_new_database(db):
    assert db.collections() == []

def test_saving_returns_the_collection_with_name_time_and_page_count(db):
    saved = db.save_collection("Pesquisa TCC", three_pages(), when=1000)
    assert saved == Collection(saved.id, "Pesquisa TCC", 1000, 3)
    assert db.collections() == [saved]

def test_the_saved_map_comes_back_exactly(db):
    original = three_pages()
    saved = db.save_collection("Mapa", original, when=1)
    loaded = db.load_collection(saved.id)
    assert loaded.active_id == 2
    assert [(p.page_id, p.parent_id, p.url, p.title, p.x, p.y, p.order) for p in loaded.pages] == [
        (p.page_id, p.parent_id, p.url, p.title, p.x, p.y, p.order) for p in original.pages
    ]

def test_the_name_is_stored_cleaned(db):
    assert db.save_collection("  Meu   mapa ", snap(page(1)), when=1).name == "Meu mapa"

def test_loading_an_unknown_collection_gives_nothing(db):
    assert db.load_collection(999) is None

def test_collections_come_with_the_most_recently_saved_first_and_ties_by_id(db):
    first = db.save_collection("A", snap(page(1)), when=10)
    second = db.save_collection("B", snap(page(1)), when=30)
    third = db.save_collection("C", snap(page(1)), when=30)
    fourth = db.save_collection("D", snap(page(1)), when=20)
    assert [c.id for c in db.collections()] == [third.id, second.id, fourth.id, first.id]

def test_at_most_five_collections_fit(db):
    for index in range(MAX_COLLECTIONS):
        db.save_collection(f"Mapa {index}", snap(page(1)), when=index)
    with pytest.raises(CollectionsFull):
        db.save_collection("Mapa extra", snap(page(1)))
    assert len(db.collections()) == MAX_COLLECTIONS

def test_deleting_one_makes_room_again(db):
    saved = [db.save_collection(f"Mapa {i}", snap(page(1)), when=i) for i in range(MAX_COLLECTIONS)]
    assert db.delete_collection(saved[2].id)
    db.save_collection("Novo", snap(page(1)), when=9)
    assert len(db.collections()) == MAX_COLLECTIONS

def test_a_refused_save_leaves_nothing_behind(db):
    for index in range(MAX_COLLECTIONS):
        db.save_collection(f"Mapa {index}", snap(page(1)), when=index)
    with pytest.raises(CollectionsFull):
        db.save_collection("Extra", three_pages())
    assert db._conn.execute("SELECT COUNT(*) FROM collection_pages").fetchone()[0] == MAX_COLLECTIONS

@pytest.mark.parametrize("other", ["pesquisa tcc", "PESQUISA TCC", "  Pesquisa   TCC ", "Pesquisa TCC"])
def test_a_name_that_already_exists_is_refused_whatever_its_case_or_spacing(db, other):
    db.save_collection("Pesquisa TCC", snap(page(1)), when=1)
    with pytest.raises(CollectionNameTaken):
        db.save_collection(other, snap(page(1)), when=2)
    assert len(db.collections()) == 1

def test_accents_do_not_make_a_name_different(db):
    db.save_collection("Coleção", snap(page(1)), when=1)
    with pytest.raises(CollectionNameTaken):
        db.save_collection("colecao", snap(page(1)), when=2)

@pytest.mark.parametrize("name", ["", "   ", "x" * (MAX_NAME_LENGTH + 1)])
def test_an_invalid_name_is_refused(db, name):
    with pytest.raises(InvalidCollectionName):
        db.save_collection(name, snap(page(1)))
    assert db.collections() == []

def test_an_empty_map_is_refused(db):
    with pytest.raises(ValueError):
        db.save_collection("Vazio", SessionSnapshot((), None))
    assert db.collections() == []

def test_updating_replaces_the_pages_the_time_and_the_active_page_but_keeps_the_name(db):
    saved = db.save_collection("Mapa", three_pages(), when=10)
    newer = snap(page(1, None, "https://novo.com", "Novo", 5.0, 5.0), active=1)
    updated = db.update_collection(saved.id, newer, when=20)
    assert updated == Collection(saved.id, "Mapa", 20, 1)
    loaded = db.load_collection(saved.id)
    assert [p.url for p in loaded.pages] == ["https://novo.com"]
    assert loaded.active_id == 1

def test_updating_keeps_an_active_page_that_is_not_the_first(db):
    saved = db.save_collection("Mapa", three_pages(), when=10)
    newer = snap(page(1, None, "https://a.com"), page(2, 1, "https://b.com"), page(3, 2, "https://c.com"), active=3)
    db.update_collection(saved.id, newer, when=20)
    assert db.load_collection(saved.id).active_id == 3

def test_updating_does_not_touch_the_other_collections(db):
    first = db.save_collection("A", three_pages(), when=1)
    second = db.save_collection("B", snap(page(1, url="https://b.com")), when=2)
    db.update_collection(second.id, snap(page(1, url="https://outro.com")), when=3)
    assert len(db.load_collection(first.id).pages) == 3
    assert db.load_collection(second.id).pages[0].url == "https://outro.com"

def test_updating_an_unknown_collection_fails_without_writing(db):
    with pytest.raises(CollectionNotFound):
        db.update_collection(42, snap(page(1)))
    assert db._conn.execute("SELECT COUNT(*) FROM collection_pages").fetchone()[0] == 0

def test_updating_with_an_empty_map_is_refused_and_keeps_the_old_pages(db):
    saved = db.save_collection("Mapa", three_pages(), when=1)
    with pytest.raises(ValueError):
        db.update_collection(saved.id, SessionSnapshot((), None))
    assert len(db.load_collection(saved.id).pages) == 3

def test_renaming_changes_only_the_name(db):
    saved = db.save_collection("Antigo", three_pages(), when=7)
    renamed = db.rename_collection(saved.id, "  Novo   nome ")
    assert renamed == Collection(saved.id, "Novo nome", 7, 3)
    assert len(db.load_collection(saved.id).pages) == 3

def test_a_renamed_collection_is_known_by_its_new_name_only(db):
    saved = db.save_collection("Antigo", snap(page(1)), when=1)
    db.rename_collection(saved.id, "Novo")
    with pytest.raises(CollectionNameTaken):
        db.save_collection("  NOVO ", snap(page(1)), when=2)
    assert db.save_collection("antigo", snap(page(1)), when=3).name == "antigo"
    third = db.save_collection("Terceiro", snap(page(1)), when=4)
    with pytest.raises(CollectionNameTaken):
        db.rename_collection(third.id, "novo")

def test_a_collection_can_change_the_case_of_its_own_name(db):
    saved = db.save_collection("mapa", snap(page(1)), when=1)
    assert db.rename_collection(saved.id, "MAPA").name == "MAPA"

def test_renaming_to_the_name_of_another_collection_is_refused(db):
    db.save_collection("Um", snap(page(1)), when=1)
    other = db.save_collection("Dois", snap(page(1)), when=2)
    with pytest.raises(CollectionNameTaken):
        db.rename_collection(other.id, "um")
    assert {c.name for c in db.collections()} == {"Um", "Dois"}

def test_renaming_an_unknown_collection_fails(db):
    with pytest.raises(CollectionNotFound):
        db.rename_collection(5, "Qualquer")

def test_renaming_to_an_invalid_name_is_refused(db):
    saved = db.save_collection("Mapa", snap(page(1)), when=1)
    with pytest.raises(InvalidCollectionName):
        db.rename_collection(saved.id, "  ")
    assert db.collections()[0].name == "Mapa"

def test_deleting_removes_the_collection_and_its_pages(db):
    saved = db.save_collection("Mapa", three_pages(), when=1)
    assert db.delete_collection(saved.id) is True
    assert db.collections() == []
    assert db.load_collection(saved.id) is None
    assert db._conn.execute("SELECT COUNT(*) FROM collection_pages").fetchone()[0] == 0

def test_deleting_an_unknown_collection_reports_false(db):
    assert db.delete_collection(77) is False

def test_the_freed_name_can_be_used_again(db):
    saved = db.save_collection("Mapa", snap(page(1)), when=1)
    db.delete_collection(saved.id)
    assert db.save_collection("mapa", snap(page(1)), when=2).name == "mapa"

def test_collections_survive_reopening_the_database(tmp_path):
    first = Storage(tmp_path / "g.db")
    saved = first.save_collection("Mapa", three_pages(), when=5)
    first.close()
    second = Storage(tmp_path / "g.db")
    assert second.collections() == [saved]
    assert second.load_collection(saved.id).active_id == 2
    second.close()

def test_collections_do_not_touch_the_automatic_session(db):
    db.save_session(snap(page(1, url="https://sessao.com")))
    db.save_collection("Mapa", snap(page(1, url="https://colecao.com")), when=1)
    assert db.load_session().pages[0].url == "https://sessao.com"
    db.clear_session()
    assert db.load_session() is None
    assert len(db.collections()) == 1

def test_the_session_does_not_touch_the_collections(db):
    saved = db.save_collection("Mapa", three_pages(), when=1)
    db.save_session(snap(page(1, url="https://sessao.com")))
    assert len(db.load_collection(saved.id).pages) == 3

def test_clearing_history_searches_and_bookmarks_leaves_the_collections(db):
    saved = db.save_collection("Mapa", three_pages(), when=1)
    db.add_visit("https://a.com")
    db.add_typed("algo")
    db.add_bookmark("https://a.com", "A")
    db.clear_visits()
    db.clear_typed()
    db.remove_bookmark("https://a.com")
    assert db.collections() == [saved]

def test_a_stored_map_with_a_cycle_or_a_bad_scheme_comes_back_repaired(db):
    saved = db.save_collection("Mapa", snap(page(1, 2), page(2, 1, url="javascript:alert(1)")), when=1)
    loaded = db.load_collection(saved.id)
    assert [p.parent_id for p in loaded.pages] == [None, 1]
    assert [p.url for p in loaded.pages] == ["https://a.com", "about:blank"]

def test_a_stored_map_with_an_unknown_active_page_falls_back_to_the_first(db):
    saved = db.save_collection("Mapa", three_pages(), when=1)
    db._conn.execute("UPDATE collections SET active_page_id = 99 WHERE id = ?", (saved.id,))
    assert db.load_collection(saved.id).active_id == 1

def test_a_collection_with_no_readable_pages_loads_as_nothing(db):
    saved = db.save_collection("Mapa", three_pages(), when=1)
    db._conn.execute("DELETE FROM collection_pages WHERE collection_id = ?", (saved.id,))
    assert db.load_collection(saved.id) is None

def test_non_finite_positions_are_stored_as_zero(db):
    saved = db.save_collection("Mapa", snap(page(1, x=float("nan"), y=float("inf"))), when=1)
    loaded = db.load_collection(saved.id)
    assert (loaded.pages[0].x, loaded.pages[0].y) == (0.0, 0.0)

def test_names_are_unique_at_the_database_level_too(db):
    db.save_collection("Mapa", snap(page(1)), when=1)
    with pytest.raises(sqlite3.IntegrityError):
        db._conn.execute(
            "INSERT INTO collections (name, name_key, saved_at) VALUES ('Outro', ?, 1)",
            (db._conn.execute("SELECT name_key FROM collections").fetchone()[0],),
        )

def test_the_null_storage_has_no_collections_and_refuses_to_write_them():
    store = NullStorage()
    assert store.collections() == []
    assert store.load_collection(1) is None
    assert store.delete_collection(1) is False
    with pytest.raises(CollectionsUnavailable):
        store.save_collection("Mapa", snap(page(1)))
    with pytest.raises(CollectionsUnavailable):
        store.update_collection(1, snap(page(1)))
    with pytest.raises(CollectionsUnavailable):
        store.rename_collection(1, "Mapa")
