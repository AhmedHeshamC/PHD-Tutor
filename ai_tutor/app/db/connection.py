"""SQLite connection management (WAL mode, thread-safe, FTS5)."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Iterator, Optional

if TYPE_CHECKING:
    from collections.abc import Iterator

from ai_tutor.app import config


def sqlite3_connect(db_path: str) -> sqlite3.Connection:
    """Open a fresh, configured SQLite connection for the given path."""
    conn: sqlite3.Connection = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
PRAGMA synchronous=NORMAL;

CREATE TABLE IF NOT EXISTS topics (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    description TEXT,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS notes (
    id         TEXT PRIMARY KEY,
    topic_id   TEXT NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,
    tags       TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_notes_topic ON notes(topic_id);

CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
    title, body, content='notes', content_rowid='rowid'
);
"""

_LOCK = threading.Lock()
# Per-path thread-local connections so each configured DB is isolated.
_local: threading.local = threading.local()


def _resolve_path(db_path: Optional[str]) -> str:
    return db_path or config.get_settings().db_path


def init_db(db_path: Optional[str] = None) -> None:
    """Create tables / FTS index if they do not exist (idempotent)."""
    path = _resolve_path(db_path)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        conn = sqlite3_connect(path)
        try:
            conn.executescript(_SCHEMA)
            conn.executescript(
                """
                CREATE TRIGGER IF NOT EXISTS notes_ai AFTER INSERT ON notes BEGIN
                    INSERT INTO notes_fts(rowid, title, body)
                    VALUES (new.rowid, new.title, new.body);
                END;
                CREATE TRIGGER IF NOT EXISTS notes_ad AFTER DELETE ON notes BEGIN
                    INSERT INTO notes_fts(notes_fts, rowid, title, body)
                    VALUES ('delete', old.rowid, old.title, old.body);
                END;
                CREATE TRIGGER IF NOT EXISTS notes_au AFTER UPDATE ON notes BEGIN
                    INSERT INTO notes_fts(notes_fts, rowid, title, body)
                    VALUES ('delete', old.rowid, old.title, old.body);
                    INSERT INTO notes_fts(rowid, title, body)
                    VALUES (new.rowid, new.title, new.body);
                END;
                """
            )
            conn.commit()
        finally:
            conn.close()


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Return a thread-local connection for the given path (created once per path/thread)."""
    path = _resolve_path(db_path)
    store = getattr(_local, "conns", None)
    if store is None:
        store = {}
        _local.conns = store  # type: ignore[attr-defined]
    conn = store.get(path)
    if conn is None:
        conn = sqlite3_connect(path)
        store[path] = conn
    return conn


# Nesting depth per connection object id (sqlite3.Connection has no __dict__).
_nest_depth_by_conn: dict[int, int] = {}


def _nest_depth(conn: sqlite3.Connection) -> int:
    return _nest_depth_by_conn.get(id(conn), 0)


def _set_nest_depth(conn: sqlite3.Connection, depth: int) -> None:
    cid = id(conn)
    if depth <= 0:
        _nest_depth_by_conn.pop(cid, None)
    else:
        _nest_depth_by_conn[cid] = depth


@contextmanager
def connection(db_path: Optional[str] = None) -> Iterator[sqlite3.Connection]:
    """Yield a connection; nested uses use SAVEPOINTs so inner rollback is local."""
    conn = get_connection(db_path)
    depth = _nest_depth(conn)
    if depth == 0:
        _set_nest_depth(conn, 1)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            _set_nest_depth(conn, 0)
    else:
        sp = f"sp_{depth}"
        _set_nest_depth(conn, depth + 1)
        conn.execute(f"SAVEPOINT {sp}")
        try:
            yield conn
            conn.execute(f"RELEASE SAVEPOINT {sp}")
        except Exception:
            conn.execute(f"ROLLBACK TO SAVEPOINT {sp}")
            conn.execute(f"RELEASE SAVEPOINT {sp}")
            raise
        finally:
            _set_nest_depth(conn, depth)
