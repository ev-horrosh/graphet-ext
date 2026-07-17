"""Merge multiple KnowledgeBackend instances (OKF + FTS + …; no vectors required)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Literal

from graphet_ext.knowledge.types import KbChunk, KbIndexEntry, KnowledgeBackend

MergeMode = Literal["score", "round_robin", "concat"]


@dataclass
class HybridKnowledge:
    """Composite :class:`KnowledgeBackend` over several backends.

    Typical SMB setup::

        hybrid = HybridKnowledge([
            OkfKnowledgeBackend("kb/policies"),
            SqliteKnowledgeBackend("data/kb.sqlite"),  # rebuilt via index_okf_to_sqlite
        ])
        chunks = await hybrid.retrieve("weekend rates", limit=5)

    Does **not** require vectors. For multi-pack OKF without FTS, prefer
    ``KnowledgeAgentFactory.from_kb_root`` map→choose→get instead.
    """

    backends: list[KnowledgeBackend] = field(default_factory=list)
    merge: MergeMode = "score"
    source_label: str = "hybrid"

    async def index(
        self,
        *,
        filters: dict[str, Any] | None = None,
    ) -> list[KbIndexEntry]:
        if not self.backends:
            return []
        results = await asyncio.gather(
            *[b.index(filters=filters) for b in self.backends],
            return_exceptions=True,
        )
        out: list[KbIndexEntry] = []
        seen: set[str] = set()
        for r in results:
            if isinstance(r, BaseException):
                continue
            for e in r:
                key = e.id
                if key in seen:
                    continue
                seen.add(key)
                out.append(e)
        return out

    async def get(self, id: str) -> KbChunk | None:
        for b in self.backends:
            try:
                chunk = await b.get(id)
            except Exception:
                continue
            if chunk is not None:
                return chunk
        return None

    async def get_many(self, ids: list[str]) -> list[KbChunk]:
        if not ids:
            return []
        by_id: dict[str, KbChunk] = {}
        for b in self.backends:
            missing = [i for i in ids if i not in by_id]
            if not missing:
                break
            try:
                chunks = await b.get_many(missing)
            except Exception:
                continue
            for c in chunks:
                by_id.setdefault(c.id, c)
        return [by_id[i] for i in ids if i in by_id]

    async def retrieve(
        self,
        query: str,
        *,
        limit: int = 5,
        filters: dict[str, Any] | None = None,
    ) -> list[KbChunk]:
        if not self.backends or limit <= 0:
            return []

        # Over-fetch per backend then merge
        per = max(limit, limit // max(len(self.backends), 1) + 1)
        results = await asyncio.gather(
            *[b.retrieve(query, limit=per, filters=filters) for b in self.backends],
            return_exceptions=True,
        )
        lists: list[list[KbChunk]] = []
        for r in results:
            if isinstance(r, BaseException):
                continue
            lists.append(list(r))

        if self.merge == "round_robin":
            merged = _round_robin(lists)
        elif self.merge == "concat":
            merged = [c for lst in lists for c in lst]
        else:
            merged = _by_score(lists)

        # Dedupe by id preserving order
        out: list[KbChunk] = []
        seen: set[str] = set()
        for c in merged:
            if c.id in seen:
                continue
            seen.add(c.id)
            out.append(c)
            if len(out) >= limit:
                break
        return out


def _by_score(lists: list[list[KbChunk]]) -> list[KbChunk]:
    flat = [c for lst in lists for c in lst]

    def key(c: KbChunk) -> tuple[int, float]:
        # Prefer scored chunks; higher score first; unscored last
        if c.score is None:
            return (1, 0.0)
        return (0, -float(c.score))

    return sorted(flat, key=key)


def _round_robin(lists: list[list[KbChunk]]) -> list[KbChunk]:
    out: list[KbChunk] = []
    if not lists:
        return out
    max_len = max(len(lst) for lst in lists)
    for i in range(max_len):
        for lst in lists:
            if i < len(lst):
                out.append(lst[i])
    return out
