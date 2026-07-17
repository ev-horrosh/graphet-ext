"""Models for support_escalate — AI cheap/strong with structured triage fields."""

from __future__ import annotations

from dataclasses import dataclass, field

from graphet.register import register_model
from pydantic import BaseModel, Field


@register_model
@dataclass
class EscalateInput:
    """Inbound support message (email, form, chat)."""

    text: str = ""
    customer_name: str = ""
    customer_email: str = ""
    customer_phone: str = ""


@register_model
@dataclass
class EscalateState:
    text: str = ""
    # Identity
    customer_name: str = ""
    customer_email: str = ""
    customer_phone: str = ""
    company_name: str = ""
    # Issue
    issue_summary: str = ""
    issue_category: str = ""  # free label from AI
    product_or_service: str = ""
    order_or_ref: str = ""  # ticket, invoice, appointment, order id if stated
    when_started: str = ""  # when the issue began, as stated
    location_or_address: str = ""
    desired_outcome: str = ""  # refund, callback, tech visit, status, …
    severity: str = "normal"  # low | normal | high
    topics: list[str] = field(default_factory=list)
    missing_info: list[str] = field(default_factory=list)
    # Routing + reply
    quality: str = "weak"  # ok | weak — route key from cheap agent
    draft: str = ""
    note: str = ""
    still_needs_human: bool = True
    risk_notes: str = ""


@register_model
@dataclass
class EscalateResult:
    result: str = ""
    quality: str = ""
    severity: str = ""
    issue_summary: str = ""
    issue_category: str = ""
    still_needs_human: bool = True


class CheapPassOut(BaseModel):
    """First-line triage — extract structure and decide auto-reply vs escalate."""

    customer_name: str = Field(default="", description="Name if present")
    customer_email: str = Field(default="", description="Email if present in the message")
    customer_phone: str = Field(default="", description="Phone if present")
    company_name: str = Field(default="", description="Company if stated")
    issue_summary: str = Field(default="", description="One-line issue summary")
    issue_category: str = Field(
        default="",
        description=(
            "Short free label "
            "(e.g. hours_faq, technical, billing, complaint, emergency, status, other)"
        ),
    )
    product_or_service: str = Field(
        default="",
        description="Product, equipment, or service line if mentioned",
    )
    order_or_ref: str = Field(
        default="",
        description="Order, invoice, ticket, or appointment reference if present",
    )
    when_started: str = Field(
        default="",
        description="When the problem started, as the customer phrased it",
    )
    location_or_address: str = Field(
        default="",
        description="Site or address if relevant and stated",
    )
    desired_outcome: str = Field(
        default="",
        description="What they want (callback, refund, tech visit, status update, …)",
    )
    severity: str = Field(
        default="normal",
        description=(
            "low | normal | high — high for safety, legal, refund disputes, "
            "active outage, no heat/AC in extreme weather, flood/gas"
        ),
    )
    topics: list[str] = Field(default_factory=list, description="Key topics mentioned")
    missing_info: list[str] = Field(
        default_factory=list,
        description="Details still needed from the customer if quality=weak",
    )
    draft: str = Field(
        default="",
        description="Short reply if quality=ok; brief acknowledgment if quality=weak",
    )
    quality: str = Field(
        default="weak",
        description=(
            'Route key: "ok" only if a complete safe reply is possible without '
            "shop-specific inventing; otherwise \"weak\""
        ),
    )
    rationale: str = Field(default="")


class StrongPassOut(BaseModel):
    draft: str = Field(default="", description="Fuller reply for owner review")
    still_needs_human: bool = Field(
        default=True,
        description="True if human should still review before send",
    )
    risk_notes: str = Field(
        default="",
        description="What the owner should watch for (refund, safety, SLA)",
    )
