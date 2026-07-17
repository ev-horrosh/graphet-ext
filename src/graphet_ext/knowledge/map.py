"""Format the knowledge index as a bounded map for LLM tool loops.

Pattern (agent / multi-step):

1. ``entries = await kb.index()``
2. ``map_text = format_index_for_prompt(entries)``  → put in system/tool context
3. LLM picks ids or paths (never sees full corpus)
4. ``chunks = await kb.get_many(chosen_ids)``
5. ``build_context(..., kb_chunks=chunks)``

This keeps the model from reading every ``.md`` file.
"""

from __future__ import annotations

from graphet_ext.knowledge.types import KbIndexEntry, KnowledgeBackend


def format_index_for_prompt(
    entries: list[KbIndexEntry],
    *,
    max_entries: int = 200,
    max_chars: int = 6000,
    include_summary: bool = True,
) -> str:
    """Render a compact knowledge map (ids + paths + tags, optional summary).

    Does **not** include full document bodies.
    """
    if not entries:
        return "Knowledge map: (empty)"

    lines = [
        "Knowledge map (index only — open a page with get(id) / get_many):",
        f"Showing {min(len(entries), max_entries)} of {len(entries)} entries.",
    ]
    used = sum(len(x) + 1 for x in lines)
    shown = 0
    for e in entries[:max_entries]:
        tags = ",".join(e.tags) if e.tags else "-"
        path = e.path or "?"
        ctype = e.meta.get("type") if e.meta else None
        type_bit = f" | type={ctype}" if ctype else ""
        line = f"- id={e.id} | {e.title} | path={path}{type_bit} | tags=[{tags}]"
        if include_summary and e.summary:
            summ = e.summary.replace("\n", " ")
            if len(summ) > 120:
                summ = summ[:119] + "…"
            line += f" | summary={summ}"
        if used + len(line) + 1 > max_chars:
            lines.append(f"…[{len(entries) - shown} more entries truncated]")
            break
        lines.append(line)
        used += len(line) + 1
        shown += 1
    return "\n".join(lines)


async def resolve_selection(
    kb: KnowledgeBackend,
    *,
    ids: list[str] | None = None,
    max_docs: int = 5,
) -> list:
    """Load only the selected ids, hard-capped by *max_docs*."""
    chosen = list(ids or [])[:max_docs]
    if not chosen:
        return []
    return await kb.get_many(chosen)
