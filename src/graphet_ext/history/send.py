"""Outbound send protocol + history-logging adapter (P1).

Apps plug a real mail/SMS transport; graphet-ext only defines the port and
optional logging of outbound messages into the interaction index.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from graphet_ext.history.sqlite import SqliteHistoryStore


@runtime_checkable
class SendPort(Protocol):
    """Vendor-neutral outbound message sender."""

    async def send(
        self,
        *,
        to: str,
        subject: str = "",
        body: str = "",
        meta: dict[str, Any] | None = None,
    ) -> str:
        """Send a message; return a provider message id or opaque receipt."""
        ...


@dataclass
class NoopSendPort:
    """Test / dry-run transport that records calls but does not send."""

    sent: list[dict[str, Any]] = field(default_factory=list)

    async def send(
        self,
        *,
        to: str,
        subject: str = "",
        body: str = "",
        meta: dict[str, Any] | None = None,
    ) -> str:
        receipt = f"noop:{len(self.sent) + 1}"
        self.sent.append(
            {
                "to": to,
                "subject": subject,
                "body": body,
                "meta": dict(meta or {}),
                "receipt": receipt,
            }
        )
        return receipt


@dataclass
class HistoryLoggingSendPort:
    """Wrap any :class:`SendPort` and log each send as an outbound interaction.

    Status defaults to ``sent``. Pass ``interaction_id`` in *meta* to update an
    existing inbound row instead of inserting a new one.
    """

    store: SqliteHistoryStore
    inner: SendPort
    workflow: str | None = None
    default_status: str = "sent"

    async def send(
        self,
        *,
        to: str,
        subject: str = "",
        body: str = "",
        meta: dict[str, Any] | None = None,
    ) -> str:
        meta = dict(meta or {})
        receipt = await self.inner.send(to=to, subject=subject, body=body, meta=meta)

        interaction_id = meta.get("interaction_id")
        run_id = meta.get("run_id")
        external_id = meta.get("external_id") or f"out:{receipt}"

        if interaction_id is not None:
            fields: dict[str, Any] = {
                "status": self.default_status,
                "final_reply": body,
                "subject": subject or None,
            }
            if run_id:
                fields["run_id"] = run_id
            self.store.update_interaction(int(interaction_id), **fields)
            return receipt

        contact_id = self.store.upsert_contact(
            to,
            name=meta.get("name"),
            company_name=meta.get("company_name"),
        )
        insert: dict[str, Any] = {
            "contact_id": contact_id,
            "status": self.default_status,
            "direction": "out",
            "subject": subject or None,
            "body_snippet": (body or "")[:500] or None,
            "final_reply": body or None,
            "external_id": external_id,
        }
        if self.workflow or meta.get("workflow"):
            insert["workflow"] = meta.get("workflow") or self.workflow
        if run_id:
            insert["run_id"] = run_id
        if meta.get("intent"):
            insert["intent"] = meta["intent"]
        if meta.get("route_key"):
            insert["route_key"] = meta["route_key"]
        try:
            self.store.insert_interaction(**insert)
        except Exception:
            # Duplicate external_id — update existing if present
            existing = self.store.get_by_external_id(str(external_id))
            if existing is not None:
                self.store.update_interaction(
                    existing,
                    status=self.default_status,
                    final_reply=body or None,
                    subject=subject or None,
                    run_id=run_id,
                )
            else:
                raise
        return receipt
