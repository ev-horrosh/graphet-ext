"""Knowledge protocols and chunk types.

Two-layer access (intentional):

1. **Index / map** — lightweight entries (id, title, path, tags, optional summary).
   Safe to show an LLM so it can *choose where to look*. Never includes full bodies.
2. **Get** — load full text only for ids/paths the agent (or retrieve) selected.

``retrieve`` remains a convenience that returns full chunks (keyword/FTS/vector)
with an explicit ``limit`` so bulk dumps stay bounded. Prefer index→get for
agent tool loops.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class KbIndexEntry:
    """One catalog row for the knowledge map (no full document body)."""

    id: str
    title: str
    path: str | None
    tags: list[str] = field(default_factory=list)
    summary: str | None = None  # short blurb only; never full SOP text
    source: str = "okf"
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class KbChunk:
    """One retrieved knowledge unit with optional ranking and citations."""

    id: str
    title: str
    text: str
    score: float | None
    source: str  # "okf" | "sqlite_fts" | "vector"
    meta: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class KnowledgeBackend(Protocol):
    """Vendor-neutral knowledge access: map first, full text only on demand.

    Implementations may be a markdown OKF folder, SQLite FTS, vectors, etc.
    Clients and agents depend on this protocol only — not a vendor SDK.
    """

    async def index(
        self,
        *,
        filters: dict[str, Any] | None = None,
    ) -> list[KbIndexEntry]:
        """Return the catalog / psych-map (paths + titles + tags, no bodies)."""
        ...

    async def get(self, id: str) -> KbChunk | None:
        """Fetch a single document body by stable id."""
        ...

    async def get_many(self, ids: list[str]) -> list[KbChunk]:
        """Fetch several bodies; order follows *ids*; missing ids omitted."""
        ...

    async def retrieve(
        self,
        query: str,
        *,
        limit: int = 5,
        filters: dict[str, Any] | None = None,
    ) -> list[KbChunk]:
        """Bounded search that returns full chunks (use limit strictly).

        For agent loops that must not auto-load bodies, use :meth:`index`
        then :meth:`get` / :meth:`get_many` instead.
        """
        ...
