"""SQLite-backed interaction history (default SMB index)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from graphet_ext.history.types import HistoryItem

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS companies (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contacts (
  id INTEGER PRIMARY KEY,
  company_id INTEGER REFERENCES companies(id),
  email TEXT NOT NULL COLLATE NOCASE UNIQUE,
  name TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS interactions (
  id INTEGER PRIMARY KEY,
  contact_id INTEGER NOT NULL REFERENCES contacts(id),
  company_id INTEGER REFERENCES companies(id),
  external_id TEXT,
  thread_id TEXT,
  direction TEXT NOT NULL DEFAULT 'in',
  subject TEXT,
  body_snippet TEXT,
  intent TEXT,
  route_key TEXT,
  draft_reply TEXT,
  final_reply TEXT,
  status TEXT NOT NULL,
  workflow TEXT,
  run_id TEXT,
  meta TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_interactions_company
  ON interactions(company_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_interactions_contact
  ON interactions(contact_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_interactions_status
  ON interactions(status);
CREATE INDEX IF NOT EXISTS idx_interactions_run
  ON interactions(run_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_interactions_external_id
  ON interactions(external_id)
  WHERE external_id IS NOT NULL;
"""

_INTERACTION_COLUMNS = frozenset(
    {
        "contact_id",
        "company_id",
        "external_id",
        "thread_id",
        "direction",
        "subject",
        "body_snippet",
        "intent",
        "route_key",
        "draft_reply",
        "final_reply",
        "status",
        "workflow",
        "run_id",
        "meta",
    }
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SqliteHistoryStore:
    """Default history backend: companies / contacts / interactions."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")

    def close(self) -> None:
        self._conn.close()

    def migrate(self) -> None:
        self._conn.executescript(SCHEMA_SQL)
        self._conn.commit()

    def _get_or_create_company(self, name: str) -> int:
        name = name.strip()
        row = self._conn.execute(
            "SELECT id FROM companies WHERE name = ?", (name,)
        ).fetchone()
        if row:
            return int(row["id"])
        cur = self._conn.execute(
            "INSERT INTO companies (name, created_at) VALUES (?, ?)",
            (name, _utc_now()),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def upsert_contact(
        self,
        email: str,
        name: str | None = None,
        company_name: str | None = None,
    ) -> int:
        email = email.strip().lower()
        company_id: int | None = None
        if company_name:
            company_id = self._get_or_create_company(company_name)

        row = self._conn.execute(
            "SELECT id, name, company_id FROM contacts WHERE email = ?",
            (email,),
        ).fetchone()
        if row:
            contact_id = int(row["id"])
            new_name = name if name is not None else row["name"]
            new_company = company_id if company_id is not None else row["company_id"]
            if new_name != row["name"] or new_company != row["company_id"]:
                self._conn.execute(
                    "UPDATE contacts SET name = ?, company_id = ? WHERE id = ?",
                    (new_name, new_company, contact_id),
                )
                self._conn.commit()
            return contact_id

        cur = self._conn.execute(
            "INSERT INTO contacts (company_id, email, name, created_at) "
            "VALUES (?, ?, ?, ?)",
            (company_id, email, name, _utc_now()),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def insert_interaction(self, **fields: Any) -> int:
        unknown = set(fields) - _INTERACTION_COLUMNS
        if unknown:
            raise ValueError(f"Unknown interaction fields: {sorted(unknown)}")
        if "status" not in fields:
            raise ValueError("status is required")
        if "contact_id" not in fields:
            raise ValueError("contact_id is required")

        data = dict(fields)
        if "meta" in data and data["meta"] is not None and not isinstance(data["meta"], str):
            data["meta"] = json.dumps(data["meta"])
        data.setdefault("direction", "in")
        now = _utc_now()
        data["created_at"] = now
        data["updated_at"] = now

        cols = list(data.keys())
        placeholders = ", ".join("?" for _ in cols)
        col_sql = ", ".join(cols)
        cur = self._conn.execute(
            f"INSERT INTO interactions ({col_sql}) VALUES ({placeholders})",
            [data[c] for c in cols],
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def update_interaction(self, interaction_id: int, **fields: Any) -> None:
        unknown = set(fields) - _INTERACTION_COLUMNS
        if unknown:
            raise ValueError(f"Unknown interaction fields: {sorted(unknown)}")
        if not fields:
            return
        data = dict(fields)
        if "meta" in data and data["meta"] is not None and not isinstance(data["meta"], str):
            data["meta"] = json.dumps(data["meta"])
        data["updated_at"] = _utc_now()
        sets = ", ".join(f"{k} = ?" for k in data)
        self._conn.execute(
            f"UPDATE interactions SET {sets} WHERE id = ?",
            [*data.values(), interaction_id],
        )
        self._conn.commit()

    def set_run_id(self, interaction_id: int, run_id: str) -> None:
        """Link an interaction row to a graphet run folder id."""
        self.update_interaction(interaction_id, run_id=run_id)

    def get_by_external_id(self, external_id: str) -> int | None:
        """Idempotency lookup by inbound Message-Id / webhook id."""
        row = self._conn.execute(
            "SELECT id FROM interactions WHERE external_id = ?",
            (external_id,),
        ).fetchone()
        return int(row["id"]) if row else None

    def get_interaction(self, interaction_id: int) -> HistoryItem | None:
        """Load one interaction by primary key."""
        row = self._conn.execute(
            """
            SELECT id, created_at, subject, intent, route_key, status,
                   draft_reply, final_reply, external_id, run_id
            FROM interactions
            WHERE id = ?
            """,
            (interaction_id,),
        ).fetchone()
        return self._row_to_item(row) if row else None

    def get_by_run_id(self, run_id: str) -> HistoryItem | None:
        """Load the interaction linked to a graphet ``run_id`` (latest if multiple)."""
        row = self._conn.execute(
            """
            SELECT id, created_at, subject, intent, route_key, status,
                   draft_reply, final_reply, external_id, run_id
            FROM interactions
            WHERE run_id = ?
            ORDER BY updated_at DESC
            LIMIT 1
            """,
            (run_id,),
        ).fetchone()
        return self._row_to_item(row) if row else None

    def get_or_create_inbound(
        self,
        *,
        email: str,
        external_id: str,
        subject: str | None = None,
        body_snippet: str | None = None,
        name: str | None = None,
        company_name: str | None = None,
        workflow: str | None = None,
        status: str = "received",
        direction: str = "in",
        **extra_fields: Any,
    ) -> tuple[int, bool]:
        """Idempotent inbound interaction.

        If *external_id* already exists, return ``(interaction_id, False)``.
        Otherwise upsert contact, insert a new row, return ``(interaction_id, True)``.

        Race-safe: concurrent inserts hit the unique index on ``external_id``;
        the loser re-fetches the winner and returns ``created=False``.
        """
        external_id = (external_id or "").strip()
        if not external_id:
            raise ValueError("external_id is required for inbound idempotency")

        existing = self.get_by_external_id(external_id)
        if existing is not None:
            return existing, False

        contact_id = self.upsert_contact(
            email, name=name, company_name=company_name
        )
        company_id: int | None = None
        if company_name:
            company_id = self._get_or_create_company(company_name.strip())
        else:
            row = self._conn.execute(
                "SELECT company_id FROM contacts WHERE id = ?",
                (contact_id,),
            ).fetchone()
            if row and row["company_id"] is not None:
                company_id = int(row["company_id"])

        fields: dict[str, Any] = {
            "contact_id": contact_id,
            "external_id": external_id,
            "status": status,
            "direction": direction,
        }
        if company_id is not None:
            fields["company_id"] = company_id
        if subject is not None:
            fields["subject"] = subject
        if body_snippet is not None:
            fields["body_snippet"] = body_snippet
        if workflow is not None:
            fields["workflow"] = workflow
        fields.update(extra_fields)

        try:
            iid = self.insert_interaction(**fields)
            return iid, True
        except sqlite3.IntegrityError:
            # Concurrent create with same external_id
            existing = self.get_by_external_id(external_id)
            if existing is not None:
                return existing, False
            raise

    def list_by_status(self, status: str, *, limit: int = 50) -> list[HistoryItem]:
        rows = self._conn.execute(
            """
            SELECT id, created_at, subject, intent, route_key, status,
                   draft_reply, final_reply, external_id, run_id
            FROM interactions
            WHERE status = ?
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (status, limit),
        ).fetchall()
        return [self._row_to_item(r) for r in rows]

    def recent(self, key: str, *, limit: int = 5) -> list[HistoryItem]:
        email = key.strip().lower()
        rows = self._conn.execute(
            """
            SELECT i.id, i.created_at, i.subject, i.intent, i.route_key, i.status,
                   i.draft_reply, i.final_reply, i.external_id, i.run_id
            FROM interactions i
            JOIN contacts c ON c.id = i.contact_id
            WHERE c.email = ?
            ORDER BY i.created_at DESC
            LIMIT ?
            """,
            (email, limit),
        ).fetchall()
        return [self._row_to_item(r) for r in rows]

    def recent_by_thread(self, thread_id: str, *, limit: int = 20) -> list[HistoryItem]:
        """Recent interactions sharing a *thread_id* (newest first)."""
        thread_id = (thread_id or "").strip()
        if not thread_id:
            return []
        rows = self._conn.execute(
            """
            SELECT id, created_at, subject, intent, route_key, status,
                   draft_reply, final_reply, external_id, run_id
            FROM interactions
            WHERE thread_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (thread_id, limit),
        ).fetchall()
        return [self._row_to_item(r) for r in rows]

    def format_for_prompt(self, key: str, *, limit: int = 5) -> str:
        rows = self.recent(key, limit=limit)
        if not rows:
            return "No prior interactions on file."
        lines: list[str] = []
        for r in rows:
            date = r.created_at[:10] if r.created_at else "?"
            outcome = (r.final_reply or r.draft_reply or "")[:80]
            lines.append(
                f"- {date} | {r.status} | {r.intent or '-'} | "
                f"{(r.subject or '')[:60]} | outcome: {outcome}"
            )
        return "Prior interactions:\n" + "\n".join(lines)

    @staticmethod
    def _row_to_item(r: sqlite3.Row) -> HistoryItem:
        return HistoryItem(
            created_at=r["created_at"],
            subject=r["subject"],
            intent=r["intent"],
            route_key=r["route_key"],
            status=r["status"],
            draft_reply=r["draft_reply"],
            final_reply=r["final_reply"],
            external_id=r["external_id"],
            run_id=r["run_id"],
            interaction_id=int(r["id"]),
        )
