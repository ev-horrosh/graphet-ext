"""Inbound channel helpers: normalize message → history → optional run."""

from graphet_ext.inbound.dispatch import dispatch_inbound
from graphet_ext.inbound.types import InboundMessage, InboundResult
from graphet_ext.inbound.webhooks import (
    parse_generic_form,
    parse_mailgun,
    parse_postmark,
    parse_webhook,
)

__all__ = [
    "InboundMessage",
    "InboundResult",
    "dispatch_inbound",
    "parse_generic_form",
    "parse_mailgun",
    "parse_postmark",
    "parse_webhook",
]
