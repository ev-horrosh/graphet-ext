"""Bounded prompt context from history + knowledge chunks."""

from __future__ import annotations

from graphet_ext.knowledge.map import format_index_for_prompt
from graphet_ext.knowledge.types import KbChunk, KbIndexEntry


def _format_chunks(chunks: list[KbChunk]) -> str:
    if not chunks:
        return "No knowledge snippets matched."
    parts: list[str] = []
    for c in chunks:
        score = f" score={c.score:.3f}" if c.score is not None else ""
        parts.append(f"[{c.id}] {c.title} (source={c.source}{score})\n{c.text.strip()}")
    return "\n\n".join(parts)


def build_context(
    *,
    ticket: str,
    history_blurb: str,
    kb_chunks: list[KbChunk],
    max_chars: int = 4000,
    kb_index: list[KbIndexEntry] | None = None,
) -> str:
    """Build a bounded block for draft prompts; include chunk ids for citations.

    Sections (when present): ticket, history, optional **index map** (no bodies),
    then full knowledge chunks you already selected. Prefer:

    * agent path: pass ``kb_index`` + only the chunks from ``get_many``
    * simple path: pass ``kb_chunks`` from ``retrieve(..., limit=N)`` only

    If the full text exceeds *max_chars*, trailing content is truncated.
    """
    sections: list[tuple[str, str]] = [
        ("Ticket", ticket.strip()),
        ("Prior interactions", history_blurb.strip()),
    ]
    if kb_index is not None:
        sections.append(
            (
                "Knowledge map (index only)",
                format_index_for_prompt(kb_index, max_chars=min(2000, max_chars // 2)),
            )
        )
    sections.append(("Knowledge", _format_chunks(kb_chunks).strip()))
    body = "\n\n".join(f"## {title}\n{text}" for title, text in sections if text)
    if len(body) <= max_chars:
        return body
    marker = "\n…[truncated]"
    keep = max(0, max_chars - len(marker))
    return body[:keep] + marker
