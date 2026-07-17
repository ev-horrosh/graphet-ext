"""Webhook/message → idempotent history row → optional graphet run."""

from __future__ import annotations

from typing import Any, Callable

from graphet_ext.history.sqlite import SqliteHistoryStore
from graphet_ext.inbound.types import InboundMessage, InboundResult
from graphet_ext.runtime.link import link_interaction_run
from graphet_ext.runtime.run_ids import last_run_id


async def dispatch_inbound(
    msg: InboundMessage,
    *,
    store: SqliteHistoryStore,
    workflow: str | None = None,
    engine: Any | None = None,
    flow: Any | None = None,
    deps: Any | None = None,
    input_factory: Callable[[InboundMessage, int], Any] | None = None,
    skip_if_exists: bool = True,
) -> InboundResult:
    """Record inbound message and optionally start a workflow run.

    1. ``get_or_create_inbound`` (dedupe on ``external_id``).
    2. If not created and *skip_if_exists*, return without running.
    3. If *engine* and *flow* given, run the flow and link ``run_id``.
    """
    external_id = (msg.external_id or "").strip()
    if not external_id:
        return InboundResult(
            interaction_id=0,
            created=False,
            error="external_id is required",
        )
    email = (msg.from_email or "").strip()
    if not email:
        return InboundResult(
            interaction_id=0,
            created=False,
            error="from_email is required",
        )

    body_snip = (msg.body or "")[:500] or None
    extra: dict[str, Any] = {}
    if msg.thread_id:
        extra["thread_id"] = msg.thread_id
    if msg.meta:
        extra["meta"] = msg.meta
    if msg.channel:
        # stash channel in meta if not already
        meta = dict(msg.meta or {})
        meta.setdefault("channel", msg.channel)
        extra["meta"] = meta

    try:
        iid, created = store.get_or_create_inbound(
            email=email,
            external_id=external_id,
            subject=msg.subject or None,
            body_snippet=body_snip,
            name=msg.name,
            company_name=msg.company_name,
            workflow=workflow,
            **extra,
        )
    except Exception as exc:
        return InboundResult(interaction_id=0, created=False, error=str(exc))

    if not created and skip_if_exists:
        return InboundResult(interaction_id=iid, created=False, skipped=True)

    if engine is None or flow is None:
        return InboundResult(interaction_id=iid, created=created)

    try:
        if input_factory is not None:
            run_input = input_factory(msg, iid)
        else:
            run_input = {
                "text": msg.body or msg.subject,
                "email": email,
                "subject": msg.subject,
                "body": msg.body,
                "external_id": external_id,
                "interaction_id": iid,
                "thread_id": msg.thread_id,
                "channel": msg.channel,
            }
        output = await engine.run(flow, input=run_input, deps=deps)
        rid = last_run_id(engine)
        if rid:
            link_interaction_run(store, iid, rid)
        return InboundResult(
            interaction_id=iid,
            created=created,
            run_id=rid,
            output=output,
        )
    except Exception as exc:
        return InboundResult(
            interaction_id=iid,
            created=created,
            error=str(exc),
        )
