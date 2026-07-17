"""Normalize common ESP / form webhooks into InboundMessage."""

from __future__ import annotations

import hashlib
import json
from typing import Any
from urllib.parse import parse_qs

from graphet_ext.inbound.types import InboundMessage


def _first(val: Any, default: str = "") -> str:
    if val is None:
        return default
    if isinstance(val, list):
        return str(val[0]) if val else default
    return str(val)


def _stable_id(*parts: str) -> str:
    raw = "|".join(p or "" for p in parts)
    return "auto:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def parse_mailgun(payload: dict[str, Any]) -> InboundMessage:
    """Mailgun inbound route / store-and-notify style fields."""
    external = (
        _first(payload.get("Message-Id"))
        or _first(payload.get("message-id"))
        or _first(payload.get("token"))
        or _stable_id(_first(payload.get("sender")), _first(payload.get("subject")), _first(payload.get("body-plain")))
    )
    sender = _first(payload.get("sender") or payload.get("from"))
    # strip "Name <email>"
    if "<" in sender and ">" in sender:
        email = sender[sender.rfind("<") + 1 : sender.rfind(">")].strip()
        name = sender[: sender.rfind("<")].strip().strip('"') or None
    else:
        email = sender
        name = None
    return InboundMessage(
        external_id=external,
        from_email=email,
        name=name,
        subject=_first(payload.get("subject")),
        body=_first(payload.get("body-plain") or payload.get("stripped-text") or payload.get("body-html")),
        thread_id=_first(payload.get("In-Reply-To") or payload.get("References")) or None,
        channel="email",
        meta={"provider": "mailgun"},
    )


def parse_postmark(payload: dict[str, Any]) -> InboundMessage:
    """Postmark inbound webhook JSON."""
    external = (
        _first(payload.get("MessageID"))
        or _first(payload.get("MessageId"))
        or _stable_id(_first(payload.get("From")), _first(payload.get("Subject")))
    )
    from_full = payload.get("FromFull") or {}
    email = _first(from_full.get("Email") if isinstance(from_full, dict) else None) or _first(
        payload.get("From")
    )
    name = None
    if isinstance(from_full, dict):
        name = _first(from_full.get("Name")) or None
    return InboundMessage(
        external_id=external,
        from_email=email,
        name=name,
        subject=_first(payload.get("Subject")),
        body=_first(payload.get("TextBody") or payload.get("HtmlBody")),
        thread_id=_first(payload.get("MailboxHash")) or None,
        channel="email",
        meta={"provider": "postmark"},
    )


def parse_generic_form(payload: dict[str, Any]) -> InboundMessage:
    """Simple contact form / generic JSON."""
    email = _first(payload.get("email") or payload.get("from") or payload.get("from_email"))
    subject = _first(payload.get("subject") or "Form submission")
    body = _first(payload.get("body") or payload.get("message") or payload.get("text"))
    external = _first(payload.get("external_id") or payload.get("id")) or _stable_id(
        email, subject, body
    )
    return InboundMessage(
        external_id=external,
        from_email=email,
        name=_first(payload.get("name")) or None,
        company_name=_first(payload.get("company")) or None,
        subject=subject,
        body=body,
        thread_id=_first(payload.get("thread_id")) or None,
        channel=_first(payload.get("channel") or "form"),
        meta={"provider": "form"},
    )


def parse_webhook(
    payload: dict[str, Any] | str | bytes,
    *,
    provider: str = "auto",
) -> InboundMessage:
    """Parse webhook body into InboundMessage.

    *provider*: ``mailgun`` | ``postmark`` | ``form`` | ``auto`` (heuristic).
    """
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode("utf-8", errors="replace")
    if isinstance(payload, str):
        text = payload.strip()
        if text.startswith("{") or text.startswith("["):
            data = json.loads(text)
        else:
            # form-urlencoded
            qs = parse_qs(text, keep_blank_values=True)
            data = {k: v[0] if len(v) == 1 else v for k, v in qs.items()}
    else:
        data = payload

    if not isinstance(data, dict):
        raise ValueError("webhook payload must be a mapping")

    prov = (provider or "auto").lower()
    if prov == "auto":
        if "body-plain" in data or "stripped-text" in data or "recipient" in data:
            prov = "mailgun"
        elif "MessageID" in data or "TextBody" in data or "FromFull" in data:
            prov = "postmark"
        else:
            prov = "form"

    if prov == "mailgun":
        return parse_mailgun(data)
    if prov == "postmark":
        return parse_postmark(data)
    if prov in ("form", "generic"):
        return parse_generic_form(data)
    raise ValueError(f"unknown provider: {provider!r}")
