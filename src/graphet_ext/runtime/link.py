"""Link history interactions to graphet runs."""

from __future__ import annotations

from typing import Any, Protocol


class _HistoryWithRunId(Protocol):
    def set_run_id(self, interaction_id: int, run_id: str) -> None: ...


def link_interaction_run(
    store: _HistoryWithRunId,
    interaction_id: int,
    run_or_id: Any,
) -> str:
    """Set ``interactions.run_id`` from a run string or object with ``.run_id``.

    Returns the normalized run id that was stored.

    Example::

        iid, created = db.get_or_create_inbound(
            email=msg.from_email,
            external_id=msg.message_id,
            subject=msg.subject,
        )
        result = await engine.run(flow, input=msg, deps=deps)
        from graphet_ext.runtime import last_run_id, link_interaction_run
        rid = last_run_id(engine)
        if rid:
            link_interaction_run(db, iid, rid)
    """
    from graphet_ext.runtime.run_ids import run_id_from

    rid = run_id_from(run_or_id)
    store.set_run_id(interaction_id, rid)
    return rid
