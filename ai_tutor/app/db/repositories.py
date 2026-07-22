"""Repository pattern for Topics and Notes (SQLite)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from ai_tutor.app.db.connection import connection
from ai_tutor.app.db.search_util import build_fts_query, is_safe_fts
from ai_tutor.app.schemas import Note, Topic

if TYPE_CHECKING:
    import sqlite3


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_epoch(dt: datetime) -> float:
    return dt.timestamp()


def _from_epoch(value: float) -> datetime:
    return datetime.fromtimestamp(value, tz=timezone.utc)


def _row_to_topic(row: sqlite3.Row) -> Topic:
    return Topic(
        id=row["id"],
        name=row["name"],
        description=row["description"],
        created_at=_from_epoch(row["created_at"]),
        updated_at=_from_epoch(row["updated_at"]),
    )


def _row_to_note(row: sqlite3.Row) -> Note:
    return Note(
        id=row["id"],
        topic_id=row["topic_id"],
        title=row["title"],
        body=row["body"],
        tags=[t for t in row["tags"].split(",") if t],
        created_at=_from_epoch(row["created_at"]),
        updated_at=_from_epoch(row["updated_at"]),
    )


# ----------------------------- TopicRepo -----------------------------
class TopicRepository:
    """CRUD for topics."""

    def __init__(self, db_path: str | None = None) -> None:
        self._db_path = db_path

    def create(self, name: str, description: str | None = None) -> Topic:
        topic_id = uuid.uuid4().hex
        now = _utcnow()
        epoch = _to_epoch(now)
        with connection(self._db_path) as conn:
            conn.execute(
                "INSERT INTO topics(id, name, description, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (topic_id, name, description, epoch, epoch),
            )
        return Topic(
            id=topic_id,
            name=name,
            description=description,
            created_at=now,
            updated_at=now,
        )

    def get(self, topic_id: str) -> Topic | None:
        with connection(self._db_path) as conn:
            row = conn.execute("SELECT * FROM topics WHERE id = ?", (topic_id,)).fetchone()
        return _row_to_topic(row) if row else None

    def get_by_name(self, name: str) -> Topic | None:
        with connection(self._db_path) as conn:
            row = conn.execute("SELECT * FROM topics WHERE name = ?", (name,)).fetchone()
        return _row_to_topic(row) if row else None

    def list(
        self, skip: int | None = None, limit: int | None = None
    ) -> list[Topic]:
        # Clamp negative values to 0; None means no limit
        skip = max(skip or 0, 0) if skip is not None else 0
        limit = max(limit or 0, 0) if limit is not None else 999999
        with connection(self._db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM topics ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                (limit, skip)
            ).fetchall()
        return [_row_to_topic(r) for r in rows]

    def delete(self, topic_id: str) -> bool:
        with connection(self._db_path) as conn:
            cur = conn.execute("DELETE FROM topics WHERE id = ?", (topic_id,))
            return cur.rowcount > 0

    def touch(self, topic_id: str) -> None:
        with connection(self._db_path) as conn:
            conn.execute(
                "UPDATE topics SET updated_at = ? WHERE id = ?",
                (_to_epoch(_utcnow()), topic_id),
            )


# ----------------------------- NoteRepo -----------------------------
class NoteRepository:
    """CRUD + full-text search for notes (per topic)."""

    def __init__(self, db_path: str | None = None) -> None:
        self._db_path = db_path

    def create(self, topic_id: str, title: str, body: str, tags: list[str] | None = None) -> Note:
        note_id = uuid.uuid4().hex
        now = _utcnow()
        epoch = _to_epoch(now)
        tag_str = ",".join(tags or [])
        with connection(self._db_path) as conn:
            conn.execute(
                "INSERT INTO notes(id, topic_id, title, body, tags, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (note_id, topic_id, title, body, tag_str, epoch, epoch),
            )
        return Note(
            id=note_id,
            topic_id=topic_id,
            title=title,
            body=body,
            tags=tags or [],
            created_at=now,
            updated_at=now,
        )

    def get(self, note_id: str) -> Note | None:
        with connection(self._db_path) as conn:
            row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return _row_to_note(row) if row else None

    def list_by_topic(
        self, topic_id: str, skip: int | None = None, limit: int | None = None
    ) -> list[Note]:
        # Clamp negative values to 0; None means no limit
        skip = max(skip or 0, 0) if skip is not None else 0
        limit = max(limit or 0, 0) if limit is not None else 999999
        sql = "SELECT * FROM notes WHERE topic_id = ? ORDER BY updated_at DESC"
        params: tuple[object, ...] = (topic_id,)
        sql += " LIMIT ?"
        params = (*params, limit)
        if skip > 0:
            sql += " OFFSET ?"
            params = (*params, skip)
        with connection(self._db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [_row_to_note(r) for r in rows]

    def search(self, topic_id: str, query: str, limit: int = 20) -> list[Note]:
        """Full-text search within a topic using FTS5.

        Malformed user input is sanitized: if the raw query is unsafe for FTS5,
        it is reduced to its individual quoted tokens (or returns empty) instead
        of raising sqlite3.OperationalError.
        """
        fts = build_fts_query(query) if is_safe_fts(query) else ""
        with connection(self._db_path) as conn:
            if not fts:
                # Fallback: match each token independently; if none valid, no rows.
                tokens = [t for t in query.split() if t]
                if not tokens:
                    return []
                fts = " OR ".join(f'"{t.replace(chr(34), chr(34) * 2)}"' for t in tokens)
            rows = conn.execute(
                """
                SELECT n.* FROM notes n
                JOIN notes_fts f ON f.rowid = n.rowid
                WHERE n.topic_id = ? AND notes_fts MATCH ?
                ORDER BY rank
                LIMIT ?
                """,
                (topic_id, fts, limit),
            ).fetchall()
        return [_row_to_note(r) for r in rows]

    def update(
        self,
        note_id: str,
        title: str | None = None,
        body: str | None = None,
        tags: list[str] | None = None,
    ) -> Note | None:
        with connection(self._db_path) as conn:
            existing = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
            if not existing:
                return None
            new_title = title if title is not None else existing["title"]
            new_body = body if body is not None else existing["body"]
            new_tags = ",".join(tags) if tags is not None else existing["tags"]
            conn.execute(
                "UPDATE notes SET title=?, body=?, tags=?, updated_at=? WHERE id=?",
                (new_title, new_body, new_tags, _to_epoch(_utcnow()), note_id),
            )
        return self.get(note_id)

    def delete(self, note_id: str) -> bool:
        with connection(self._db_path) as conn:
            cur = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            return cur.rowcount > 0

    def count_by_topic(self, topic_id: str) -> int:
        with connection(self._db_path) as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM notes WHERE topic_id = ?", (topic_id,)
            ).fetchone()
        return int(row["c"]) if row else 0
