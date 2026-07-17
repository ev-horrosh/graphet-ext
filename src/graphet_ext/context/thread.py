"""Conversation / thread packing for draft prompts."""

from __future__ import annotations

from graphet_ext.history.sqlite import SqliteHistoryStore
from graphet_ext.history.types import HistoryItem
from graphet_ext.runtime.gates import WaitingGate


def pack_contact_thread(
    store: SqliteHistoryStore,
    *,
    email: str | None = None,
    thread_id: str | None = None,
    limit: int = 10,
    max_chars: int = 3000,
    include_waiting_gates: list[WaitingGate] | None = None,
) -> str:
    """Build a bounded conversation blurb (oldest → newest).

    Provide *email* and/or *thread_id*. If both are set, *thread_id* wins.
    """
    if thread_id:
        rows = store.recent_by_thread(thread_id, limit=limit)
        header = f"Thread {thread_id}"
    elif email:
        rows = store.recent(email, limit=limit)
        header = f"Contact {email.strip().lower()}"
    else:
        return "No conversation key provided."

    if not rows:
        return f"{header}: no prior interactions."

    # recent_* is newest-first; reverse for conversation order
    chronological = list(reversed(rows))
    lines = [f"Conversation ({header}):"]
    for r in chronological:
        lines.append(_format_line(r))

    if include_waiting_gates:
        open_gates = [
            g
            for g in include_waiting_gates
            if any(r.run_id == g.run_id for r in rows if r.run_id)
        ]
        if open_gates:
            lines.append("Open approvals:")
            for g in open_gates:
                prev = g.state_preview.get("draft") or g.state_preview.get("draft_reply") or ""
                lines.append(
                    f"- {g.workflow}/{g.run_id} @{g.node_name}"
                    + (f" draft={str(prev)[:80]}" if prev else "")
                )

    body = "\n".join(lines)
    if len(body) <= max_chars:
        return body
    marker = "\n…[truncated]"
    return body[: max(0, max_chars - len(marker))] + marker


def _format_line(r: HistoryItem) -> str:
    date = (r.created_at or "?")[:10]
    subject = (r.subject or "")[:60]
    outcome = (r.final_reply or r.draft_reply or "")[:100]
    intent = r.intent or "-"
    return f"- {date} | {r.status} | {intent} | {subject} | {outcome}"
