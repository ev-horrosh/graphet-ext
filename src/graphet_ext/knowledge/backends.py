"""Knowledge backend implementations for the KnowledgeBackend protocol."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from graphet_ext.knowledge.okf import OkfKnowledge, render_okf_markdown
from graphet_ext.knowledge.types import KbChunk, KbIndexEntry, KnowledgeBackend


@dataclass
class OkfKnowledgeBackend:
    """OKF v0.1 bundle backend using OkfKnowledge."""

    root: str | Path
    default_type: str = "Note"
    summary_chars: int = 200
    cache_bodies: bool = True

    def __post_init__(self) -> None:
        self._kb = OkfKnowledge(
            self.root,
            default_type=self.default_type,
            summary_chars=self.summary_chars,
            cache_bodies=self.cache_bodies,
        )

    async def index(
        self,
        *,
        filters: dict[str, Any] | None = None,
    ) -> list[KbIndexEntry]:
        entries = await self._kb.index(filters=filters)
        return [
            KbIndexEntry(
                id=e.id,
                title=e.title,
                path=e.path,
                tags=list(e.tags),
                summary=e.summary,
                source="okf",
                meta=dict(e.meta),
            )
            for e in entries
        ]

    async def get(self, id: str) -> KbChunk | None:
        chunk = await self._kb.get(id)
        if chunk is None:
            return None
        return KbChunk(
            id=chunk.id,
            title=chunk.title,
            text=chunk.text,
            score=chunk.score,
            source="okf",
            meta=dict(chunk.meta),
        )

    async def get_many(self, ids: list[str]) -> list[KbChunk]:
        chunks = await self._kb.get_many(ids)
        return [
            KbChunk(
                id=c.id,
                title=c.title,
                text=c.text,
                score=c.score,
                source="okf",
                meta=dict(c.meta),
            )
            for c in chunks
        ]

    async def retrieve(
        self,
        query: str,
        *,
        limit: int = 5,
        filters: dict[str, Any] | None = None,
    ) -> list[KbChunk]:
        chunks = await self._kb.retrieve(query, limit=limit, filters=filters)
        return [
            KbChunk(
                id=c.id,
                title=c.title,
                text=c.text,
                score=c.score,
                source="okf",
                meta=dict(c.meta),
            )
            for c in chunks
        ]

    def upsert(
        self,
        id: str,
        title: str,
        body: str,
        *,
        type: str | None = None,
        tags: list[str] | None = None,
        meta: dict[str, Any] | None = None,
        path: str | None = None,
    ) -> Path:
        """Create or update a concept document in the OKF bundle."""
        root = Path(self.root)
        root.mkdir(parents=True, exist_ok=True)

        # Determine path from id if not provided
        if path is None:
            path = f"{id}.md"
        elif not path.endswith(".md"):
            path = f"{path}.md"

        abs_path = root / path
        abs_path.parent.mkdir(parents=True, exist_ok=True)

        # Build frontmatter
        fm_meta = {"type": type or self.default_type}
        if tags:
            fm_meta["tags"] = tags
        if meta:
            fm_meta.update(meta)

        content = render_okf_markdown(
            type=fm_meta["type"],
            body=body,
            title=title,
            tags=fm_meta.get("tags"),
            extra_meta={k: v for k, v in fm_meta.items() if k not in ("type", "tags", "title")},
        )

        abs_path.write_text(content, encoding="utf-8")

        # Reload index to pick up new file
        self._kb.reload()

        return abs_path


@dataclass
class SqliteKnowledgeBackend:
    """SQLite FTS5 backend for structured knowledge with full-text search.

    Schema:
    - documents: id, title, path, body, tags (JSON), meta (JSON), created_at, updated_at
    - documents_fts: FTS5 virtual table on (title, body, tags)
    """

    db_path: str | Path
    table: str = "documents"
    fts_table: str = "documents_fts"

    def __post_init__(self) -> None:
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        cur = self._conn.cursor()
        # Main table
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.table} (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                path TEXT,
                body TEXT NOT NULL,
                tags TEXT NOT NULL DEFAULT '[]',
                meta TEXT NOT NULL DEFAULT '{{}}',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
        """)
        # FTS5 virtual table
        cur.execute(f"""
            CREATE VIRTUAL TABLE IF NOT EXISTS {self.fts_table} USING fts5(
                title, body, tags, content={self.table}, content_rowid=rowid
            )
        """)
        # Triggers to keep FTS in sync
        cur.execute(f"""
            CREATE TRIGGER IF NOT EXISTS {self.table}_ai AFTER INSERT ON {self.table} BEGIN
                INSERT INTO {self.fts_table}(rowid, title, body, tags)
                VALUES (new.rowid, new.title, new.body, new.tags);
            END
        """)
        cur.execute(f"""
            CREATE TRIGGER IF NOT EXISTS {self.table}_ad AFTER DELETE ON {self.table} BEGIN
                INSERT INTO {self.fts_table}({self.fts_table}, rowid, title, body, tags)
                VALUES ('delete', old.rowid, old.title, old.body, old.tags);
            END
        """)
        cur.execute(f"""
            CREATE TRIGGER IF NOT EXISTS {self.table}_au AFTER UPDATE ON {self.table} BEGIN
                INSERT INTO {self.fts_table}({self.fts_table}, rowid, title, body, tags)
                VALUES ('delete', old.rowid, old.title, old.body, old.tags);
                INSERT INTO {self.fts_table}(rowid, title, body, tags)
                VALUES (new.rowid, new.title, new.body, new.tags);
            END
        """)
        self._conn.commit()

    def upsert(
        self,
        id: str,
        title: str,
        body: str,
        path: str | None = None,
        tags: list[str] | None = None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        """Insert or update a document."""
        cur = self._conn.cursor()
        tags_json = json.dumps(tags or [])
        meta_json = json.dumps(meta or {})
        cur.execute(
            f"""
            INSERT INTO {self.table} (id, title, path, body, tags, meta, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(id) DO UPDATE SET
                title=excluded.title,
                path=excluded.path,
                body=excluded.body,
                tags=excluded.tags,
                meta=excluded.meta,
                updated_at=datetime('now')
            """,
            (id, title, path, body, tags_json, meta_json),
        )
        self._conn.commit()

    async def index(
        self,
        *,
        filters: dict[str, Any] | None = None,
    ) -> list[KbIndexEntry]:
        cur = self._conn.cursor()
        sql = f"SELECT id, title, path, tags, meta FROM {self.table}"
        params: list[Any] = []
        if filters:
            conditions = []
            for k, v in filters.items():
                if k in ("tags", "meta"):
                    conditions.append(f"json_extract({k}, '$') LIKE ?")
                    params.append(f"%{v}%")
                else:
                    conditions.append(f"{k} = ?")
                    params.append(v)
            if conditions:
                sql += " WHERE " + " AND ".join(conditions)
        cur.execute(sql, params)
        rows = cur.fetchall()
        return [
            KbIndexEntry(
                id=r["id"],
                title=r["title"],
                path=r["path"],
                tags=json.loads(r["tags"]),
                summary=None,
                source="sqlite",
                meta=json.loads(r["meta"]),
            )
            for r in rows
        ]

    async def get(self, id: str) -> KbChunk | None:
        cur = self._conn.cursor()
        cur.execute(
            f"SELECT id, title, path, body, tags, meta FROM {self.table} WHERE id = ?",
            (id,),
        )
        r = cur.fetchone()
        if not r:
            return None
        return KbChunk(
            id=r["id"],
            title=r["title"],
            text=r["body"],
            score=None,
            source="sqlite",
            meta=json.loads(r["meta"]),
        )

    async def get_many(self, ids: list[str]) -> list[KbChunk]:
        if not ids:
            return []
        placeholders = ",".join("?" * len(ids))
        cur = self._conn.cursor()
        cur.execute(
            f"SELECT id, title, path, body, tags, meta FROM {self.table} WHERE id IN ({placeholders})",
            ids,
        )
        rows = cur.fetchall()
        # Preserve order of requested ids
        by_id = {r["id"]: r for r in rows}
        out = []
        for id in ids:
            if id in by_id:
                r = by_id[id]
                out.append(
                    KbChunk(
                        id=r["id"],
                        title=r["title"],
                        text=r["body"],
                        score=None,
                        source="sqlite",
                        meta=json.loads(r["meta"]),
                    )
                )
        return out

    async def retrieve(
        self,
        query: str,
        *,
        limit: int = 5,
        filters: dict[str, Any] | None = None,
    ) -> list[KbChunk]:
        cur = self._conn.cursor()
        # Build FTS query with optional filters
        sql = f"""
            SELECT d.id, d.title, d.path, d.body, d.tags, d.meta,
                   bm25({self.fts_table}) as rank
            FROM {self.fts_table} f
            JOIN {self.table} d ON d.rowid = f.rowid
            WHERE {self.fts_table} MATCH ?
        """
        params: list[Any] = [query]
        if filters:
            for k, v in filters.items():
                if k == "tags":
                    sql += " AND json_extract(d.tags, '$') LIKE ?"
                    params.append(f"%{v}%")
                elif k in ("meta",):
                    sql += " AND json_extract(d.meta, '$') LIKE ?"
                    params.append(f"%{v}%")
        sql += f" ORDER BY rank LIMIT {limit}"
        cur.execute(sql, params)
        rows = cur.fetchall()
        return [
            KbChunk(
                id=r["id"],
                title=r["title"],
                text=r["body"],
                score=-r["rank"] if r["rank"] is not None else None,  # lower rank = better
                source="sqlite_fts",
                meta=json.loads(r["meta"]),
            )
            for r in rows
        ]

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> SqliteKnowledgeBackend:
        return self

    def __exit__(self, *exc) -> None:
        self.close()


__all__ = ["OkfKnowledgeBackend", "SqliteKnowledgeBackend"]