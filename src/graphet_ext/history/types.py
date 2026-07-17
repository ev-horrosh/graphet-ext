"""History protocols and shared item types."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class HistoryItem:
    """One prior interaction suitable for prompts or UI lists."""

    created_at: str
    subject: str | None
    intent: str | None
    route_key: str | None
    status: str
    draft_reply: str | None
    final_reply: str | None
    external_id: str | None = None
    run_id: str | None = None
    interaction_id: int | None = None


@runtime_checkable
class HistoryBackend(Protocol):
    """Queryable business history for agent context."""

    def recent(self, key: str, *, limit: int = 5) -> list[HistoryItem]:
        """Return recent interactions for *key* (typically an email)."""
        ...

    def format_for_prompt(self, key: str, *, limit: int = 5) -> str:
        """Short multi-line blurb for draft prompts."""
        ...
