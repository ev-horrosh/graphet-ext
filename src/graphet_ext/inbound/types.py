"""Inbound message types for channel-agnostic dispatch."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class InboundMessage:
    """Normalized inbound payload (email, SMS, form, webhook, …)."""

    external_id: str
    from_email: str
    subject: str = ""
    body: str = ""
    name: str | None = None
    company_name: str | None = None
    thread_id: str | None = None
    channel: str = "email"
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class InboundResult:
    """Outcome of :func:`~graphet_ext.inbound.dispatch.dispatch_inbound`."""

    interaction_id: int
    created: bool
    run_id: str | None = None
    output: Any = None
    skipped: bool = False
    error: str | None = None
