import logging
import sqlite3
import pytest
from guild.core import storage as storage_module
from guild.core.session import SessionPage, SessionSnapshot
from guild.core.storage import NullStorage, SchemaTooNewError, Storage, open_storage

@pytest.fixture
def db(tmp_path):
    store = Storage(tmp_path / "guild.db")
    yield store
    store.close()

def raw(path):
    return sqlite3.connect(path)

def snap(*pages, active=None):
    return SessionSnapshot(tuple(pages), active if active is not None else pages[0].page_id)

def page(page_id, parent_id=None, url="https://a.com", title="A", x=1.0, y=2.0, order=None):
    return SessionPage(page_id, parent_id, url, title, x, y, page_id if order is None else order)

def test_a_new_database_has_all_the_tables_and_schema_version_four(db, tmp_path):
    assert db.schema_version == 4
    names = {r[0] for r in raw(tmp_path / "guild.db").execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"visits", "bookmarks", "sessions", "session_pages", "typed_inputs", "collections", "collection_pages", "logins"} <= names
    indexes = {r[0] for r in raw(tmp_path / "guild.db").execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "idx_typed_inputs_typed_at" in indexes

def test_the_database_uses_wal_and_enforces_foreign_keys(db, tmp_path):
    assert db._conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert db._conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1

def test_parent_directories_are_created(tmp_path):
    store = Storage(tmp_path / "a" / "b" / "guild.db")
    assert (tmp_path / "a" / "b" / "guild.db").exists()
    store.close()

def test_reopening_keeps_data_and_does_not_migrate_again(tmp_path, monkeypatch):
    first = Storage(tmp_path / "g.db")
    first.add_visit("https://a.com", "A")
    first.close()
    calls = []
    monkeypatch.setattr(
        storage_module,
        "MIGRATIONS",
        (
            lambda conn: calls.append(1),
            lambda conn: calls.append(2),
            lambda conn: calls.append(3),
            lambda conn: calls.append(4),
        ),
    )
    second = Storage(tmp_path / "g.db")
    assert calls == []
    assert [v.url for v in second.visits()] == ["https://a.com"]
    second.close()

def test_pending_migrations_run_in_order_and_keep_existing_data(tmp_path, monkeypatch):
    first = Storage(tmp_path / "g.db")
    first.add_visit("https://a.com", "A")
    first.close()
    order = []

    def to_5(conn):
        order.append(5)
        conn.execute("ALTER TABLE visits ADD COLUMN note TEXT NOT NULL DEFAULT ''")

    def to_6(conn):
        order.append(6)
        conn.execute("CREATE TABLE extra (id INTEGER PRIMARY KEY)")

    monkeypatch.setattr(storage_module, "MIGRATIONS", storage_module.MIGRATIONS + (to_5, to_6))
    store = Storage(tmp_path / "g.db")
    assert order == [5, 6]
    assert store.schema_version == 6
    assert store._conn.execute("SELECT url, note FROM visits").fetchall() == [("https://a.com", "")]
    store.close()

def test_a_failing_migration_leaves_the_database_untouched(tmp_path, monkeypatch):
    first = Storage(tmp_path / "g.db")
    first.add_visit("https://a.com", "A")
    first.close()

    def broken(conn):
        conn.execute("CREATE TABLE half_done (id INTEGER)")
        raise RuntimeError("falhou")

    monkeypatch.setattr(storage_module, "MIGRATIONS", storage_module.MIGRATIONS + (broken,))
    with pytest.raises(RuntimeError):
        Storage(tmp_path / "g.db")
    connection = raw(tmp_path / "g.db")
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 4
    assert connection.execute("SELECT name FROM sqlite_master WHERE name='half_done'").fetchone() is None
    assert connection.execute("SELECT COUNT(*) FROM visits").fetchone()[0] == 1

def test_a_database_from_a_newer_guild_is_refused_and_left_alone(tmp_path):
    path = tmp_path / "g.db"
    connection = raw(path)
    connection.execute("PRAGMA user_version = 99")
    connection.execute("CREATE TABLE futuro (x)")
    connection.commit()
    connection.close()
    with pytest.raises(SchemaTooNewError):
        Storage(path)
    result = open_storage(path)
    assert isinstance(result, NullStorage)
    assert raw(path).execute("PRAGMA user_version").fetchone()[0] == 99
    assert sorted(p.name for p in tmp_path.iterdir() if not p.name.endswith(("-wal", "-shm"))) == ["g.db"]

def test_any_version_above_the_known_ones_is_refused(tmp_path):
    path = tmp_path / "g.db"
    Storage(path).close()
    for version in (5, 6, 7, 8):
        connection = raw(path)
        connection.execute(f"PRAGMA user_version = {version}")
        connection.commit()
        connection.close()
        with pytest.raises(SchemaTooNewError):
            Storage(path)

def test_visits_come_newest_first_with_ties_broken_by_id(db):
    db.add_visit("https://a.com", "A", when=100)
    db.add_visit("https://b.com", "B", when=300)
    db.add_visit("https://c.com", "C", when=300)
    db.add_visit("https://d.com", "D", when=200)
    assert [v.title for v in db.visits()] == ["C", "B", "D", "A"]

def test_visits_respect_the_limit_and_store_the_time(db):
    for number in range(5):
        db.add_visit(f"https://{number}.com", str(number), when=number)
    assert [v.title for v in db.visits(limit=2)] == ["4", "3"]
    assert db.visits(limit=1)[0].visited_at == 4

def test_visit_time_defaults_to_now(db, monkeypatch):
    monkeypatch.setattr(storage_module.time, "time", lambda: 1234.9)
    db.add_visit("https://a.com")
    assert db.visits()[0].visited_at == 1234

def test_visit_search_matches_title_or_address_ignoring_case(db):
    db.add_visit("https://example.org/news", "Notícias", when=1)
    db.add_visit("https://other.com", "Python Docs", when=2)
    assert [v.title for v in db.visits(query="PYTHON")] == ["Python Docs"]
    assert [v.title for v in db.visits(query="example.org")] == ["Notícias"]
    assert db.visits(query="   ") == db.visits()
    assert db.visits(query="nada") == []

def test_visit_search_treats_wildcards_literally(db):
    db.add_visit("https://a.com/a_b", "um", when=1)
    db.add_visit("https://a.com/axb", "dois", when=2)
    db.add_visit("https://a.com/100%", "tres", when=3)
    assert [v.title for v in db.visits(query="a_b")] == ["um"]
    assert [v.title for v in db.visits(query="%")] == ["tres"]
    assert db.visits(query="\\") == []

def test_delete_one_visit_and_clear_all(db):
    first = db.add_visit("https://a.com", "A", when=1)
    db.add_visit("https://b.com", "B", when=2)
    assert db.delete_visit(first) is True
    assert db.delete_visit(first) is False
    assert [v.title for v in db.visits()] == ["B"]
    assert db.clear_visits() == 1
    assert db.visits() == []
    assert db.clear_visits() == 0

def test_clearing_visits_since_removes_the_boundary_and_everything_newer_only(db):
    db.add_visit("https://old.com", "old", when=99)
    db.add_visit("https://edge.com", "edge", when=100)
    db.add_visit("https://new.com", "new", when=150)
    assert sorted(db.clear_visits_since(100)) == ["https://edge.com", "https://new.com"]
    assert [v.title for v in db.visits()] == ["old"]

def test_an_address_with_an_older_visit_is_not_reported_as_forgotten(db):
    db.add_visit("https://a.com", "A1", when=50)
    db.add_visit("https://a.com", "A2", when=200)
    db.add_visit("https://b.com", "B", when=210)
    assert db.clear_visits_since(100) == ["https://b.com"]
    assert [v.title for v in db.visits()] == ["A1"]

def test_a_forgotten_address_is_listed_once_however_many_visits_it_had(db):
    for when in (200, 210, 220):
        db.add_visit("https://a.com", "A", when=when)
    assert db.clear_visits_since(100) == ["https://a.com"]
    assert db.visits() == []

def test_clearing_visits_since_a_later_time_changes_nothing(db):
    db.add_visit("https://a.com", "A", when=10)
    assert db.clear_visits_since(11) == []
    assert len(db.visits()) == 1

def test_clearing_visits_since_on_an_empty_history_reports_nothing(db):
    assert db.clear_visits_since(0) == []

def test_clearing_visits_since_zero_empties_the_history(db):
    db.add_visit("https://a.com", "A", when=1)
    db.add_visit("https://b.com", "B", when=2)
    assert sorted(db.clear_visits_since(0)) == ["https://a.com", "https://b.com"]
    assert db.visits() == []

def test_clearing_visits_since_leaves_searches_bookmarks_session_and_collections(db):
    db.add_visit("https://a.com", "A", when=200)
    db.add_typed("algo", when=200)
    db.add_bookmark("https://a.com", "A", when=200)
    snapshot = snap(page(1))
    db.save_session(snapshot)
    saved = db.save_collection("Mapa", snap(page(1)), when=200)
    db.clear_visits_since(100)
    assert db.typed() == ["algo"]
    assert len(db.bookmarks()) == 1
    assert db.load_session() == snapshot
    assert db.collections() == [saved]

def test_clearing_typed_inputs_since_removes_the_boundary_and_newer_only(db):
    db.add_typed("old", when=99)
    db.add_typed("edge", when=100)
    db.add_typed("new", when=150)
    assert db.clear_typed_since(100) == 2
    assert db.typed() == ["old"]
    assert db.clear_typed_since(100) == 0

def test_a_text_typed_again_counts_as_recent(db):
    db.add_typed("gatos", when=50)
    db.add_typed("gatos", when=200)
    assert db.clear_typed_since(100) == 1
    assert db.typed() == []

def test_clearing_typed_inputs_since_a_later_time_changes_nothing(db):
    db.add_typed("a", when=10)
    assert db.clear_typed_since(11) == 0
    assert db.typed() == ["a"]

def test_clearing_typed_inputs_since_leaves_visits_and_bookmarks(db):
    db.add_typed("a", when=200)
    db.add_visit("https://a.com", "A", when=200)
    db.add_bookmark("https://a.com", "A", when=200)
    db.clear_typed_since(100)
    assert len(db.visits()) == 1 and len(db.bookmarks()) == 1

def test_adding_a_bookmark_twice_updates_the_title_and_keeps_one_row(db):
    first = db.add_bookmark("https://a.com", "A", when=10)
    again = db.add_bookmark("https://a.com", "Novo título", when=99)
    assert again.id == first.id
    assert again.created_at == 10
    assert again.title == "Novo título"
    assert len(db.bookmarks()) == 1

def test_bookmark_queries(db):
    db.add_bookmark("https://a.com", "Alpha", when=1)
    db.add_bookmark("https://b.com", "Beta", when=2)
    assert [b.title for b in db.bookmarks()] == ["Beta", "Alpha"]
    assert [b.title for b in db.bookmarks(query="alph")] == ["Alpha"]
    assert [b.title for b in db.bookmarks(query="b.com")] == ["Beta"]
    assert db.is_bookmarked("https://a.com") and not db.is_bookmarked("https://z.com")
    assert db.remove_bookmark("https://a.com") is True
    assert db.remove_bookmark("https://a.com") is False
    assert not db.is_bookmarked("https://a.com")

def test_visits_and_bookmarks_are_independent(db):
    db.add_bookmark("https://a.com", "A")
    db.add_visit("https://a.com", "A")
    db.clear_visits()
    assert db.is_bookmarked("https://a.com")

def test_session_round_trip(db):
    saved = snap(page(1, None, "https://a.com", "A", 1.5, -2.5), page(2, 1, "https://b.com", "B", 10.0, 20.0), active=2)
    db.save_session(saved)
    assert db.load_session() == saved

def test_no_session_until_one_is_saved(db):
    assert db.load_session() is None

def test_saving_again_replaces_the_previous_session(db):
    db.save_session(snap(page(1), page(2, 1), page(3, 1), active=3))
    newer = snap(page(2, None, "https://c.com", "C"), active=2)
    db.save_session(newer)
    assert db.load_session() == newer
    assert db._conn.execute("SELECT COUNT(*) FROM session_pages").fetchone()[0] == 1

def test_clear_session_removes_the_pages_too(db):
    db.save_session(snap(page(1), page(2, 1)))
    db.clear_session()
    assert db.load_session() is None
    assert db._conn.execute("SELECT COUNT(*) FROM session_pages").fetchone()[0] == 0

def test_a_failed_save_keeps_the_previous_session(db):
    good = snap(page(1, None, "https://a.com", "A"), page(2, 1, "https://b.com", "B"), active=2)
    db.save_session(good)
    broken = SessionSnapshot((page(7), page(7, None, "https://dup.com")), 7)
    with pytest.raises(sqlite3.IntegrityError):
        db.save_session(broken)
    assert db.load_session() == good
    db.save_session(good)

def test_not_a_number_coordinates_are_stored_as_zero(db):
    db.save_session(snap(page(1, x=float("nan"), y=float("inf"))))
    loaded = db.load_session().pages[0]
    assert (loaded.x, loaded.y) == (0.0, 0.0)

def test_loading_repairs_rows_that_were_edited_outside_guild(db, tmp_path):
    db.save_session(snap(page(1), page(2, 1)))
    outside = raw(tmp_path / "guild.db")
    outside.execute("UPDATE session_pages SET url = 'javascript:alert(1)', parent_id = 42 WHERE page_id = 2")
    outside.execute("UPDATE sessions SET active_page_id = 77")
    outside.commit()
    outside.close()
    loaded = db.load_session()
    assert loaded.pages[1].url == "about:blank"
    assert loaded.pages[1].parent_id is None
    assert loaded.active_id == 1

def test_a_session_saved_by_one_connection_is_read_by_another(tmp_path):
    first = Storage(tmp_path / "g.db")
    saved = snap(page(1), page(2, 1), active=2)
    first.save_session(saved)
    first.close()
    second = Storage(tmp_path / "g.db")
    assert second.load_session() == saved
    second.close()

def test_the_null_storage_has_the_same_methods_and_stores_nothing():
    def public(cls):
        return {n for n in dir(cls) if not n.startswith("_")}

    assert public(NullStorage) == public(Storage)
    null = NullStorage()
    assert null.persistent is False and Storage(":memory:").persistent is True
    null.save_session(snap(page(1)))
    assert null.load_session() is None
    assert null.add_visit("https://a.com", "A") == 0 and null.visits() == []
    assert null.delete_visit(1) is False and null.clear_visits() == 0
    assert null.clear_visits_since(1) == [] and null.clear_typed_since(1) == 0
    assert null.update_visit_title(1, "x") is False
    bookmark = null.add_bookmark("https://a.com", "A")
    assert (bookmark.url, bookmark.title) == ("https://a.com", "A")
    assert null.bookmarks() == [] and not null.is_bookmarked("https://a.com") and null.remove_bookmark("x") is False
    assert null.add_typed("google.com") is None and null.typed() == [] and null.clear_typed() == 0
    null.clear_session()
    null.close()

def test_a_corrupt_file_is_set_aside_and_replaced(tmp_path, caplog):
    path = tmp_path / "guild.db"
    path.write_bytes(b"isto nao e um banco de dados " * 40)
    with caplog.at_level(logging.WARNING, logger="guild.storage"):
        store = open_storage(path)
    assert isinstance(store, Storage)
    store.add_visit("https://a.com", "A")
    assert [v.url for v in store.visits()] == ["https://a.com"]
    aside = [p for p in tmp_path.iterdir() if ".corrompido-" in p.name]
    assert len(aside) == 1 and aside[0].read_bytes().startswith(b"isto nao e")
    assert "ilegível" in caplog.text
    store.close()

def test_an_unopenable_path_falls_back_to_null_storage_without_moving_anything(tmp_path, caplog):
    folder = tmp_path / "guild.db"
    folder.mkdir()
    with caplog.at_level(logging.WARNING, logger="guild.storage"):
        store = open_storage(folder)
    assert isinstance(store, NullStorage)
    assert folder.is_dir() and [p.name for p in tmp_path.iterdir()] == ["guild.db"]
    assert caplog.text

def test_a_parent_that_is_a_file_falls_back_to_null_storage(tmp_path):
    blocker = tmp_path / "arquivo"
    blocker.write_text("x")
    assert isinstance(open_storage(blocker / "guild.db"), NullStorage)

def test_updating_a_visit_title_changes_only_that_visit(db):
    first = db.add_visit("https://a.com", "Antes", when=100)
    second = db.add_visit("https://b.com", "Outra", when=200)
    assert db.update_visit_title(first, "Depois") is True
    titles = {v.id: v.title for v in db.visits()}
    assert titles == {first: "Depois", second: "Outra"}

def test_updating_an_unknown_visit_changes_nothing(db):
    db.add_visit("https://a.com", "A", when=100)
    assert db.update_visit_title(999, "x") is False
    assert [v.title for v in db.visits()] == ["A"]

def test_updating_a_visit_title_does_not_touch_time_or_address(db):
    visit = db.add_visit("https://a.com", "A", when=123)
    db.update_visit_title(visit, "B")
    stored = db.visits()[0]
    assert (stored.url, stored.visited_at, stored.title) == ("https://a.com", 123, "B")

def test_typed_inputs_come_newest_first_and_start_empty(db):
    assert db.typed() == []
    db.add_typed("google.com", when=100)
    db.add_typed("gatos pretos", when=300)
    db.add_typed("python.org", when=200)
    assert db.typed() == ["gatos pretos", "python.org", "google.com"]

def test_typing_the_same_text_again_moves_it_to_the_top_without_duplicating(db):
    db.add_typed("a", when=100)
    db.add_typed("b", when=100)
    db.add_typed("a", when=100)
    assert db.typed() == ["a", "b"]
    db.add_typed("b", when=50)
    assert db.typed() == ["a", "b"]
    assert db._conn.execute("SELECT COUNT(*) FROM typed_inputs").fetchone()[0] == 2

def test_typed_text_is_trimmed_and_empty_text_is_ignored(db):
    db.add_typed("  gatos  ", when=1)
    db.add_typed("   ", when=2)
    db.add_typed("", when=3)
    assert db.typed() == ["gatos"]

def test_typed_text_keeps_the_exact_case_and_accents_that_were_typed(db):
    db.add_typed("Notícias", when=1)
    db.add_typed("noticias", when=2)
    assert db.typed() == ["noticias", "Notícias"]

def test_only_the_newest_typed_inputs_are_kept(db, monkeypatch):
    monkeypatch.setattr(storage_module, "MAX_TYPED", 3)
    for number in range(6):
        db.add_typed(f"t{number}", when=number)
    assert db.typed() == ["t5", "t4", "t3"]
    assert db._conn.execute("SELECT COUNT(*) FROM typed_inputs").fetchone()[0] == 3

def test_the_real_limit_is_a_few_hundred(db):
    assert 200 <= storage_module.MAX_TYPED <= 500
    for number in range(storage_module.MAX_TYPED + 20):
        db.add_typed(f"t{number}", when=number)
    assert len(db.typed()) == storage_module.MAX_TYPED
    assert db.typed()[0] == f"t{storage_module.MAX_TYPED + 19}"

def test_clearing_typed_inputs_reports_how_many_and_leaves_everything_else(db):
    db.add_typed("a", when=1)
    db.add_typed("b", when=2)
    db.add_visit("https://a.com", "A")
    db.add_bookmark("https://a.com", "A")
    assert db.clear_typed() == 2
    assert db.clear_typed() == 0
    assert db.typed() == []
    assert len(db.visits()) == 1 and len(db.bookmarks()) == 1

def test_clearing_the_history_keeps_the_typed_inputs(db):
    db.add_typed("a", when=1)
    db.add_visit("https://a.com", "A")
    db.clear_visits()
    assert db.typed() == ["a"]

def test_typed_inputs_survive_reopening(tmp_path):
    first = Storage(tmp_path / "g.db")
    first.add_typed("google.com", when=5)
    first.close()
    second = Storage(tmp_path / "g.db")
    assert second.typed() == ["google.com"]
    second.close()

def test_a_version_one_database_gains_the_newer_tables_and_keeps_its_data(tmp_path):
    path = tmp_path / "g.db"
    connection = raw(path)
    storage_module._migrate_to_1(connection)
    connection.execute("PRAGMA user_version = 1")
    connection.execute("INSERT INTO visits (title, url, visited_at) VALUES ('A', 'https://a.com', 1)")
    connection.execute("INSERT INTO bookmarks (title, url, created_at) VALUES ('A', 'https://a.com', 1)")
    connection.commit()
    connection.close()
    store = Storage(path)
    assert store.schema_version == 4
    assert [v.url for v in store.visits()] == ["https://a.com"]
    assert [b.url for b in store.bookmarks()] == ["https://a.com"]
    assert store.typed() == []
    store.add_typed("x", when=1)
    assert store.typed() == ["x"]
    assert store.collections() == []
    store.save_collection("A", snap(page(1)), when=1)
    assert [c.name for c in store.collections()] == ["A"]
    store.close()

def test_a_version_two_database_gains_the_collection_tables_and_keeps_its_data(tmp_path):
    path = tmp_path / "g.db"
    connection = raw(path)
    storage_module._migrate_to_1(connection)
    storage_module._migrate_to_2(connection)
    connection.execute("PRAGMA user_version = 2")
    connection.execute("INSERT INTO typed_inputs (text, typed_at) VALUES ('x', 1)")
    connection.commit()
    connection.close()
    store = Storage(path)
    assert store.schema_version == 4
    assert store.typed() == ["x"]
    assert store.collections() == []
    store.close()

def test_typed_text_with_quotes_and_percent_signs_is_stored_literally(db):
    db.add_typed("50% 'off' \"x\"; DROP TABLE visits", when=1)
    assert db.typed() == ["50% 'off' \"x\"; DROP TABLE visits"]
    assert db.visits() == []

def test_a_login_is_saved_with_its_site_username_and_time(db):
    saved = db.add_login("https://a.com", "alice", when=100)
    assert (saved.origin, saved.username, saved.saved_at) == ("https://a.com", "alice", 100)
    assert saved.id > 0
    assert db.login("https://a.com", "alice") == saved
    assert db.logins() == [saved]

def test_saving_the_same_login_again_refreshes_the_time_and_keeps_one_row(db):
    first = db.add_login("https://a.com", "alice", when=100)
    again = db.add_login("https://a.com", "alice", when=500)
    assert again.id == first.id and again.saved_at == 500
    assert len(db.logins()) == 1

def test_logins_differ_by_site_and_by_exact_username(db):
    db.add_login("https://a.com", "alice", when=1)
    db.add_login("https://a.com", "Alice", when=2)
    db.add_login("https://b.com", "alice", when=3)
    db.add_login("https://a.com:8443", "alice", when=4)
    assert len(db.logins()) == 4
    assert db.login("https://a.com", "ALICE") is None

def test_logins_come_newest_first_and_can_be_filtered_by_site(db):
    db.add_login("https://a.com", "old", when=1)
    db.add_login("https://b.com", "other", when=2)
    db.add_login("https://a.com", "tie-one", when=3)
    db.add_login("https://a.com", "tie-two", when=3)
    assert [login.username for login in db.logins()] == ["tie-two", "tie-one", "other", "old"]
    assert [login.username for login in db.logins("https://a.com")] == ["tie-two", "tie-one", "old"]
    assert db.logins("https://c.com") == []

def test_a_login_can_be_deleted_once(db):
    db.add_login("https://a.com", "alice", when=1)
    db.add_login("https://a.com", "bob", when=2)
    assert db.delete_login("https://a.com", "alice") is True
    assert db.delete_login("https://a.com", "alice") is False
    assert [login.username for login in db.logins()] == ["bob"]

def test_login_text_with_quotes_and_percent_signs_is_stored_literally(db):
    name = "50% 'off' \"x\"; DROP TABLE logins"
    db.add_login("https://a.com", name, when=1)
    assert db.login("https://a.com", name).username == name
    assert len(db.logins()) == 1

def test_logins_survive_reopening_the_database(tmp_path):
    first = Storage(tmp_path / "g.db")
    first.add_login("https://a.com", "alice", when=7)
    first.close()
    second = Storage(tmp_path / "g.db")
    assert [(login.origin, login.username, login.saved_at) for login in second.logins()] == [("https://a.com", "alice", 7)]
    second.close()

def test_clearing_visits_typed_text_and_the_session_keeps_the_logins(db):
    db.add_login("https://a.com", "alice", when=1)
    db.add_visit("https://a.com", "A", when=1)
    db.add_typed("x", when=1)
    db.save_session(snap(page(1)))
    db.clear_visits()
    db.clear_visits_since(0)
    db.clear_typed()
    db.clear_typed_since(0)
    db.clear_session()
    assert [login.username for login in db.logins()] == ["alice"]

def test_a_version_three_database_gains_the_logins_table_and_keeps_its_data(tmp_path):
    path = tmp_path / "g.db"
    connection = raw(path)
    for migrate in storage_module.MIGRATIONS[:3]:
        migrate(connection)
    connection.execute("PRAGMA user_version = 3")
    connection.execute("INSERT INTO visits (title, url, visited_at) VALUES ('A', 'https://a.com', 1)")
    connection.commit()
    connection.close()
    store = Storage(path)
    assert store.schema_version == 4
    assert [v.url for v in store.visits()] == ["https://a.com"]
    assert store.logins() == []
    store.add_login("https://a.com", "alice", when=1)
    assert len(store.logins()) == 1
    store.close()

def test_the_null_storage_keeps_no_logins():
    null = NullStorage()
    saved = null.add_login("https://a.com", "alice", when=5)
    assert (saved.origin, saved.username, saved.saved_at) == ("https://a.com", "alice", 5)
    assert null.logins() == [] and null.logins("https://a.com") == []
    assert null.login("https://a.com", "alice") is None
    assert null.delete_login("https://a.com", "alice") is False
