"""Dedicated SQLite log for site chat turns (session_id, time, content)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


_SCHEMA = """\
CREATE TABLE IF NOT EXISTS chat_turns (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL,
  created_at TEXT NOT NULL,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  used_knowledge INTEGER NOT NULL DEFAULT 0,
  used_calculation INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_chat_turns_session
  ON chat_turns(session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_chat_turns_created
  ON chat_turns(created_at DESC);
"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass(frozen=True)
class ChatTurnRow:
    id: int
    session_id: str
    created_at: str
    role: str
    content: str
    used_knowledge: bool = False
    used_calculation: bool = False


class ChatLogStore:
    """Append-only chat transcript store (dedicated to the chat agent)."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self.migrate()

    def migrate(self) -> None:
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def append(
        self,
        *,
        session_id: str,
        role: str,
        content: str,
        used_knowledge: bool = False,
        used_calculation: bool = False,
        created_at: str | None = None,
    ) -> int:
        sid = (session_id or "").strip()
        if not sid:
            raise ValueError("session_id is required")
        r = (role or "").strip().lower()
        if r not in ("user", "assistant", "system"):
            raise ValueError("role must be user, assistant, or system")
        body = (content or "").strip()
        if not body:
            raise ValueError("content is required")
        ts = created_at or _utc_now()
        cur = self._conn.execute(
            """
            INSERT INTO chat_turns
              (session_id, created_at, role, content, used_knowledge, used_calculation)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                sid,
                ts,
                r,
                body,
                1 if used_knowledge else 0,
                1 if used_calculation else 0,
            ),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def list_session(self, session_id: str, *, limit: int = 500) -> list[ChatTurnRow]:
        rows = self._conn.execute(
            """
            SELECT id, session_id, created_at, role, content,
                   used_knowledge, used_calculation
            FROM chat_turns
            WHERE session_id = ?
            ORDER BY id ASC
            LIMIT ?
            """,
            (session_id, limit),
        ).fetchall()
        return [self._row(r) for r in rows]

    def recent(
        self,
        *,
        limit: int = 50,
        session_id: str | None = None,
        role: str | None = None,
    ) -> list[ChatTurnRow]:
        sql = """
            SELECT id, session_id, created_at, role, content,
                   used_knowledge, used_calculation
            FROM chat_turns
            WHERE 1=1
        """
        params: list[Any] = []
        if session_id:
            sql += " AND session_id = ?"
            params.append(session_id)
        if role:
            sql += " AND role = ?"
            params.append(role.strip().lower())
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(sql, params).fetchall()
        return [self._row(r) for r in rows]

    def list_sessions(self, *, limit: int = 50) -> list[dict[str, Any]]:
        """Recent sessions with turn counts and last activity."""
        rows = self._conn.execute(
            """
            SELECT session_id,
                   COUNT(*) AS turn_count,
                   MIN(created_at) AS first_at,
                   MAX(created_at) AS last_at
            FROM chat_turns
            GROUP BY session_id
            ORDER BY MAX(id) DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def iter_user_questions(self, *, limit: int = 100) -> Iterator[ChatTurnRow]:
        """Visitor questions only — handy for a shop 'what are they asking?' skim."""
        for row in self.recent(limit=limit, role="user"):
            yield row

    @staticmethod
    def _row(r: sqlite3.Row) -> ChatTurnRow:
        return ChatTurnRow(
            id=int(r["id"]),
            session_id=str(r["session_id"]),
            created_at=str(r["created_at"]),
            role=str(r["role"]),
            content=str(r["content"]),
            used_knowledge=bool(r["used_knowledge"]),
            used_calculation=bool(r["used_calculation"]),
        )
