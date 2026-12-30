from __future__ import annotations
import logging
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from guild.core.map_collections import (
    MAX_COLLECTIONS,
    Collection,
    CollectionNameTaken,
    CollectionNotFound,
    CollectionsFull,
    CollectionsUnavailable,
    name_key,
    validate_name,
)
from guild.core.logins import Login
from guild.core.session import SessionPage, SessionSnapshot, cleaned, finite

logger = logging.getLogger("guild.storage")

MAIN_SESSION_ID = 1
MEMORY = ":memory:"
MAX_TYPED = 300

class SchemaTooNewError(Exception):
    pass

@dataclass(frozen=True)
class Visit:
    id: int
    title: str
    url: str
    visited_at: int

@dataclass(frozen=True)
class Bookmark:
    id: int
    title: str
    url: str
    created_at: int

def _migrate_to_1(conn: sqlite3.Connection) -> None:
    statements = (
        """CREATE TABLE visits (
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL,
            visited_at INTEGER NOT NULL
        )""",
        "CREATE INDEX idx_visits_visited_at ON visits (visited_at)",
        """CREATE TABLE bookmarks (
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL UNIQUE,
            created_at INTEGER NOT NULL
        )""",
        """CREATE TABLE sessions (
            id INTEGER PRIMARY KEY,
            updated_at INTEGER NOT NULL,
            active_page_id INTEGER
        )""",
        """CREATE TABLE session_pages (
            session_id INTEGER NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
            page_id INTEGER NOT NULL,
            parent_id INTEGER,
            url TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            x REAL NOT NULL,
            y REAL NOT NULL,
            creation_order INTEGER NOT NULL,
            PRIMARY KEY (session_id, page_id)
        )""",
    )
    for statement in statements:
        conn.execute(statement)

def _migrate_to_2(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE typed_inputs (
            id INTEGER PRIMARY KEY,
            text TEXT NOT NULL UNIQUE,
            typed_at INTEGER NOT NULL
        )"""
    )
    conn.execute("CREATE INDEX idx_typed_inputs_typed_at ON typed_inputs (typed_at)")

def _migrate_to_3(conn: sqlite3.Connection) -> None:
    statements = (
        """CREATE TABLE collections (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            name_key TEXT NOT NULL UNIQUE,
            saved_at INTEGER NOT NULL,
            active_page_id INTEGER
        )""",
        """CREATE TABLE collection_pages (
            collection_id INTEGER NOT NULL REFERENCES collections (id) ON DELETE CASCADE,
            page_id INTEGER NOT NULL,
            parent_id INTEGER,
            url TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            x REAL NOT NULL,
            y REAL NOT NULL,
            creation_order INTEGER NOT NULL,
            PRIMARY KEY (collection_id, page_id)
        )""",
    )
    for statement in statements:
        conn.execute(statement)

def _migrate_to_4(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE logins (
            id INTEGER PRIMARY KEY,
            origin TEXT NOT NULL,
            username TEXT NOT NULL,
            saved_at INTEGER NOT NULL,
            UNIQUE (origin, username)
        )"""
    )

MIGRATIONS = (_migrate_to_1, _migrate_to_2, _migrate_to_3, _migrate_to_4)

def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")

class Storage:
    persistent = True

    def __init__(self, path: str | Path = MEMORY):
        self._path = str(path)
        if self._path != MEMORY:
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._path, isolation_level=None, timeout=1.0)
        try:
            self._conn.execute("PRAGMA foreign_keys = ON")
            if self._path != MEMORY:
                self._conn.execute("PRAGMA journal_mode = WAL")
                self._conn.execute("PRAGMA synchronous = NORMAL")
            self._migrate()
        except Exception:
            self._conn.close()
            raise

    @property
    def schema_version(self) -> int:
        return self._conn.execute("PRAGMA user_version").fetchone()[0]

    @contextmanager
    def _transaction(self):
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield self._conn
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")

    def _migrate(self) -> None:
        version = self.schema_version
        if version > len(MIGRATIONS):
            raise SchemaTooNewError(
                f"O banco está na versão {version}, mas este Guild só conhece até a {len(MIGRATIONS)}"
            )
        for target in range(version, len(MIGRATIONS)):
            with self._transaction() as conn:
                MIGRATIONS[target](conn)
                conn.execute(f"PRAGMA user_version = {target + 1}")

    def close(self) -> None:
        self._conn.close()

    def add_visit(self, url: str, title: str = "", when: int | None = None) -> int:
        stamp = int(time.time() if when is None else when)
        with self._transaction() as conn:
            cursor = conn.execute(
                "INSERT INTO visits (title, url, visited_at) VALUES (?, ?, ?)", (title, url, stamp)
            )
        return cursor.lastrowid

    def visits(self, limit: int = 200, query: str = "") -> list[Visit]:
        sql = "SELECT id, title, url, visited_at FROM visits"
        params: list = []
        if query.strip():
            pattern = f"%{_escape_like(query.strip())}%"
            sql += " WHERE title LIKE ? ESCAPE '\\' OR url LIKE ? ESCAPE '\\'"
            params += [pattern, pattern]
        sql += " ORDER BY visited_at DESC, id DESC LIMIT ?"
        params.append(limit)
        return [Visit(*row) for row in self._conn.execute(sql, params)]

    def update_visit_title(self, visit_id: int, title: str) -> bool:
        with self._transaction() as conn:
            return conn.execute("UPDATE visits SET title = ? WHERE id = ?", (title, visit_id)).rowcount > 0

    def delete_visit(self, visit_id: int) -> bool:
        with self._transaction() as conn:
            return conn.execute("DELETE FROM visits WHERE id = ?", (visit_id,)).rowcount > 0

    def clear_visits(self) -> int:
        with self._transaction() as conn:
            return conn.execute("DELETE FROM visits").rowcount

    def clear_visits_since(self, since: int) -> list[str]:
        with self._transaction() as conn:
            forgotten = [
                row[0]
                for row in conn.execute(
                    "SELECT DISTINCT url FROM visits WHERE visited_at >= ?1 "
                    "AND url NOT IN (SELECT url FROM visits WHERE visited_at < ?1)",
                    (since,),
                )
            ]
            conn.execute("DELETE FROM visits WHERE visited_at >= ?", (since,))
        return forgotten

    def add_bookmark(self, url: str, title: str = "", when: int | None = None) -> Bookmark:
        stamp = int(time.time() if when is None else when)
        with self._transaction() as conn:
            conn.execute(
                "INSERT INTO bookmarks (title, url, created_at) VALUES (?, ?, ?) "
                "ON CONFLICT (url) DO UPDATE SET title = excluded.title",
                (title, url, stamp),
            )
            row = conn.execute("SELECT id, title, url, created_at FROM bookmarks WHERE url = ?", (url,)).fetchone()
        return Bookmark(*row)

    def remove_bookmark(self, url: str) -> bool:
        with self._transaction() as conn:
            return conn.execute("DELETE FROM bookmarks WHERE url = ?", (url,)).rowcount > 0

    def is_bookmarked(self, url: str) -> bool:
        return self._conn.execute("SELECT 1 FROM bookmarks WHERE url = ?", (url,)).fetchone() is not None

    def bookmarks(self, query: str = "") -> list[Bookmark]:
        sql = "SELECT id, title, url, created_at FROM bookmarks"
        params: list = []
        if query.strip():
            pattern = f"%{_escape_like(query.strip())}%"
            sql += " WHERE title LIKE ? ESCAPE '\\' OR url LIKE ? ESCAPE '\\'"
            params += [pattern, pattern]
        sql += " ORDER BY created_at DESC, id DESC"
        return [Bookmark(*row) for row in self._conn.execute(sql, params)]

    def add_typed(self, text: str, when: int | None = None) -> None:
        text = text.strip()
        if not text:
            return
        stamp = int(time.time() if when is None else when)
        with self._transaction() as conn:
            conn.execute("DELETE FROM typed_inputs WHERE text = ?", (text,))
            conn.execute("INSERT INTO typed_inputs (text, typed_at) VALUES (?, ?)", (text, stamp))
            conn.execute(
                "DELETE FROM typed_inputs WHERE id NOT IN "
                "(SELECT id FROM typed_inputs ORDER BY typed_at DESC, id DESC LIMIT ?)",
                (MAX_TYPED,),
            )

    def typed(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT text FROM typed_inputs ORDER BY typed_at DESC, id DESC LIMIT ?", (MAX_TYPED,)
        )
        return [row[0] for row in rows]

    def clear_typed(self) -> int:
        with self._transaction() as conn:
            return conn.execute("DELETE FROM typed_inputs").rowcount

    def clear_typed_since(self, since: int) -> int:
        with self._transaction() as conn:
            return conn.execute("DELETE FROM typed_inputs WHERE typed_at >= ?", (since,)).rowcount

    def add_login(self, origin: str, username: str, when: int | None = None) -> Login:
        stamp = int(time.time() if when is None else when)
        with self._transaction() as conn:
            conn.execute(
                "INSERT INTO logins (origin, username, saved_at) VALUES (?, ?, ?) "
                "ON CONFLICT (origin, username) DO UPDATE SET saved_at = excluded.saved_at",
                (origin, username, stamp),
            )
            row = conn.execute(
                "SELECT id, origin, username, saved_at FROM logins WHERE origin = ? AND username = ?",
                (origin, username),
            ).fetchone()
        return Login(*row)

    def login(self, origin: str, username: str) -> Login | None:
        row = self._conn.execute(
            "SELECT id, origin, username, saved_at FROM logins WHERE origin = ? AND username = ?",
            (origin, username),
        ).fetchone()
        return None if row is None else Login(*row)

    def logins(self, origin: str | None = None) -> list[Login]:
        sql = "SELECT id, origin, username, saved_at FROM logins"
        params: tuple = ()
        if origin is not None:
            sql += " WHERE origin = ?"
            params = (origin,)
        sql += " ORDER BY saved_at DESC, id DESC"
        return [Login(*row) for row in self._conn.execute(sql, params)]

    def delete_login(self, origin: str, username: str) -> bool:
        with self._transaction() as conn:
            return conn.execute(
                "DELETE FROM logins WHERE origin = ? AND username = ?", (origin, username)
            ).rowcount > 0

    def save_session(self, snapshot: SessionSnapshot) -> None:
        with self._transaction() as conn:
            conn.execute(
                "INSERT INTO sessions (id, updated_at, active_page_id) VALUES (?, ?, ?) "
                "ON CONFLICT (id) DO UPDATE SET updated_at = excluded.updated_at, "
                "active_page_id = excluded.active_page_id",
                (MAIN_SESSION_ID, int(time.time()), snapshot.active_id),
            )
            conn.execute("DELETE FROM session_pages WHERE session_id = ?", (MAIN_SESSION_ID,))
            conn.executemany(
                "INSERT INTO session_pages "
                "(session_id, page_id, parent_id, url, title, x, y, creation_order) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (MAIN_SESSION_ID, p.page_id, p.parent_id, p.url, p.title, finite(p.x), finite(p.y), p.order)
                    for p in snapshot.pages
                ],
            )

    def load_session(self) -> SessionSnapshot | None:
        head = self._conn.execute(
            "SELECT active_page_id FROM sessions WHERE id = ?", (MAIN_SESSION_ID,)
        ).fetchone()
        if head is None:
            return None
        rows = self._conn.execute(
            "SELECT page_id, parent_id, url, title, x, y, creation_order "
            "FROM session_pages WHERE session_id = ? ORDER BY creation_order, page_id",
            (MAIN_SESSION_ID,),
        ).fetchall()
        return cleaned([SessionPage(*row) for row in rows], head[0])

    def clear_session(self) -> None:
        with self._transaction() as conn:
            conn.execute("DELETE FROM sessions WHERE id = ?", (MAIN_SESSION_ID,))

    @staticmethod
    def _write_collection_pages(conn: sqlite3.Connection, collection_id: int, snapshot: SessionSnapshot) -> None:
        conn.execute("DELETE FROM collection_pages WHERE collection_id = ?", (collection_id,))
        conn.executemany(
            "INSERT INTO collection_pages "
            "(collection_id, page_id, parent_id, url, title, x, y, creation_order) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (collection_id, p.page_id, p.parent_id, p.url, p.title, finite(p.x), finite(p.y), p.order)
                for p in snapshot.pages
            ],
        )

    @staticmethod
    def _read_collection(conn: sqlite3.Connection, collection_id: int) -> Collection:
        row = conn.execute(
            "SELECT c.id, c.name, c.saved_at, "
            "(SELECT COUNT(*) FROM collection_pages p WHERE p.collection_id = c.id) "
            "FROM collections c WHERE c.id = ?",
            (collection_id,),
        ).fetchone()
        if row is None:
            raise CollectionNotFound(collection_id)
        return Collection(*row)

    def collections(self) -> list[Collection]:
        rows = self._conn.execute(
            "SELECT c.id, c.name, c.saved_at, "
            "(SELECT COUNT(*) FROM collection_pages p WHERE p.collection_id = c.id) "
            "FROM collections c ORDER BY c.saved_at DESC, c.id DESC"
        )
        return [Collection(*row) for row in rows]

    def save_collection(self, name: str, snapshot: SessionSnapshot, when: int | None = None) -> Collection:
        name = validate_name(name)
        if not snapshot.pages:
            raise ValueError("O mapa está vazio")
        stamp = int(time.time() if when is None else when)
        with self._transaction() as conn:
            if conn.execute("SELECT COUNT(*) FROM collections").fetchone()[0] >= MAX_COLLECTIONS:
                raise CollectionsFull(MAX_COLLECTIONS)
            if conn.execute("SELECT 1 FROM collections WHERE name_key = ?", (name_key(name),)).fetchone():
                raise CollectionNameTaken(name)
            cursor = conn.execute(
                "INSERT INTO collections (name, name_key, saved_at, active_page_id) VALUES (?, ?, ?, ?)",
                (name, name_key(name), stamp, snapshot.active_id),
            )
            self._write_collection_pages(conn, cursor.lastrowid, snapshot)
            return self._read_collection(conn, cursor.lastrowid)

    def update_collection(self, collection_id: int, snapshot: SessionSnapshot, when: int | None = None) -> Collection:
        if not snapshot.pages:
            raise ValueError("O mapa está vazio")
        stamp = int(time.time() if when is None else when)
        with self._transaction() as conn:
            changed = conn.execute(
                "UPDATE collections SET saved_at = ?, active_page_id = ? WHERE id = ?",
                (stamp, snapshot.active_id, collection_id),
            ).rowcount
            if not changed:
                raise CollectionNotFound(collection_id)
            self._write_collection_pages(conn, collection_id, snapshot)
            return self._read_collection(conn, collection_id)

    def rename_collection(self, collection_id: int, name: str) -> Collection:
        name = validate_name(name)
        with self._transaction() as conn:
            clash = conn.execute(
                "SELECT id FROM collections WHERE name_key = ? AND id != ?", (name_key(name), collection_id)
            ).fetchone()
            if clash is not None:
                raise CollectionNameTaken(name)
            changed = conn.execute(
                "UPDATE collections SET name = ?, name_key = ? WHERE id = ?",
                (name, name_key(name), collection_id),
            ).rowcount
            if not changed:
                raise CollectionNotFound(collection_id)
            return self._read_collection(conn, collection_id)

    def delete_collection(self, collection_id: int) -> bool:
        with self._transaction() as conn:
            return conn.execute("DELETE FROM collections WHERE id = ?", (collection_id,)).rowcount > 0

    def load_collection(self, collection_id: int) -> SessionSnapshot | None:
        head = self._conn.execute(
            "SELECT active_page_id FROM collections WHERE id = ?", (collection_id,)
        ).fetchone()
        if head is None:
            return None
        rows = self._conn.execute(
            "SELECT page_id, parent_id, url, title, x, y, creation_order "
            "FROM collection_pages WHERE collection_id = ? ORDER BY creation_order, page_id",
            (collection_id,),
        ).fetchall()
        return cleaned([SessionPage(*row) for row in rows], head[0])

class NullStorage:
    persistent = False
    schema_version = 0

    def close(self) -> None:
        return None

    def add_visit(self, url: str, title: str = "", when: int | None = None) -> int:
        return 0

    def visits(self, limit: int = 200, query: str = "") -> list[Visit]:
        return []

    def update_visit_title(self, visit_id: int, title: str) -> bool:
        return False

    def delete_visit(self, visit_id: int) -> bool:
        return False

    def clear_visits(self) -> int:
        return 0

    def clear_visits_since(self, since: int) -> list[str]:
        return []

    def add_bookmark(self, url: str, title: str = "", when: int | None = None) -> Bookmark:
        return Bookmark(0, title, url, int(time.time() if when is None else when))

    def remove_bookmark(self, url: str) -> bool:
        return False

    def is_bookmarked(self, url: str) -> bool:
        return False

    def bookmarks(self, query: str = "") -> list[Bookmark]:
        return []

    def add_typed(self, text: str, when: int | None = None) -> None:
        return None

    def typed(self) -> list[str]:
        return []

    def clear_typed(self) -> int:
        return 0

    def clear_typed_since(self, since: int) -> int:
        return 0

    def add_login(self, origin: str, username: str, when: int | None = None) -> Login:
        return Login(0, origin, username, int(time.time() if when is None else when))

    def login(self, origin: str, username: str) -> Login | None:
        return None

    def logins(self, origin: str | None = None) -> list[Login]:
        return []

    def delete_login(self, origin: str, username: str) -> bool:
        return False

    def save_session(self, snapshot: SessionSnapshot) -> None:
        return None

    def load_session(self) -> SessionSnapshot | None:
        return None

    def clear_session(self) -> None:
        return None

    def collections(self) -> list[Collection]:
        return []

    def save_collection(self, name: str, snapshot: SessionSnapshot, when: int | None = None) -> Collection:
        raise CollectionsUnavailable()

    def update_collection(self, collection_id: int, snapshot: SessionSnapshot, when: int | None = None) -> Collection:
        raise CollectionsUnavailable()

    def rename_collection(self, collection_id: int, name: str) -> Collection:
        raise CollectionsUnavailable()

    def delete_collection(self, collection_id: int) -> bool:
        return False

    def load_collection(self, collection_id: int) -> SessionSnapshot | None:
        return None

def _set_corrupt_file_aside(path: Path) -> Path:
    target = path.with_name(f"{path.name}.corrompido-{int(time.time())}")
    path.rename(target)
    for suffix in ("-wal", "-shm"):
        extra = path.with_name(path.name + suffix)
        if extra.exists():
            extra.unlink()
    return target

def open_storage(path: str | Path) -> Storage | NullStorage:
    file = Path(path)
    try:
        return Storage(file)
    except SchemaTooNewError as error:
        logger.warning("%s. Os dados não serão lidos nem gravados nesta execução.", error)
    except sqlite3.OperationalError as error:
        logger.warning("Não foi possível abrir o banco: %s", error)
    except sqlite3.DatabaseError as error:
        try:
            moved = _set_corrupt_file_aside(file)
            logger.warning("Banco ilegível (%s). Arquivo guardado em %s; um novo foi criado.", error, moved)
            return Storage(file)
        except (OSError, sqlite3.Error) as second:
            logger.warning("Não foi possível recriar o banco: %s", second)
    except OSError as error:
        logger.warning("Não foi possível abrir o banco: %s", error)
    return NullStorage()
