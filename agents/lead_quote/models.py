"""Models for lead_quote — structured job + quote fields (generic service SMB)."""

from __future__ import annotations

from dataclasses import dataclass, field

from graphet.register import register_model
from pydantic import BaseModel, Field


@register_model
@dataclass
class LeadQuoteInput:
    """Inbound lead (web form, marketplace, email body)."""

    text: str = ""
    customer_email: str = ""
    customer_name: str = ""
    customer_phone: str = ""
    source: str = ""  # web_form, referral, marketplace, …


@register_model
@dataclass
class LeadQuoteState:
    text: str = ""
    # Contact
    customer_name: str = ""
    customer_email: str = ""
    customer_phone: str = ""
    company_name: str = ""
    # Job / site
    job_type: str = ""
    job_summary: str = ""
    site_type: str = ""  # residential | commercial | other / free label
    location_or_address: str = ""
    square_feet: int | None = None
    quantity_or_units: int | None = None
    preferred_date: str = ""
    preferred_time: str = ""
    urgency: str = "normal"  # normal | urgent
    budget_hint: str = ""
    access_notes: str = ""  # gate codes, hours on site, constraints (as stated)
    # Quote
    estimate_usd: float | None = None
    estimate_low_usd: float | None = None
    estimate_high_usd: float | None = None
    currency: str = "USD"
    pricing_notes: str = ""
    assumptions: str = ""
    missing_fields: list[str] = field(default_factory=list)
    draft: str = ""
    note: str = ""


@register_model
@dataclass
class LeadQuoteResult:
    result: str = ""
    estimate_usd: float | None = None
    estimate_low_usd: float | None = None
    estimate_high_usd: float | None = None
    job_type: str = ""
    job_summary: str = ""
    urgency: str = ""
    missing_fields: list[str] = field(default_factory=list)


class LeadExtractOut(BaseModel):
    """Structured lead from free text — do not invent missing values."""

    customer_name: str = Field(default="", description="Contact name if stated")
    customer_email: str = Field(default="", description="Email if in the message")
    customer_phone: str = Field(default="", description="Phone if stated")
    company_name: str = Field(
        default="",
        description="Business or organization name if stated; empty for consumers",
    )
    job_type: str = Field(
        default="",
        description=(
            "Short free label for the work category "
            "(e.g. install, repair, maintenance, remodel, other) — not a hard enum"
        ),
    )
    job_summary: str = Field(
        default="",
        description="One or two sentences describing the requested work",
    )
    site_type: str = Field(
        default="",
        description="residential | commercial | other if clear; else empty",
    )
    location_or_address: str = Field(
        default="",
        description="Site address or area if given; empty if not",
    )
    square_feet: int | None = Field(
        default=None,
        description="Size if stated or clearly inferable; else null — do not invent",
    )
    quantity_or_units: int | None = Field(
        default=None,
        description="Count of units/items/rooms if relevant; null if unknown",
    )
    preferred_date: str = Field(
        default="",
        description=(
            "Requested start/work date as YYYY-MM-DD when unambiguous; "
            "else natural phrase (e.g. next week) or empty"
        ),
    )
    preferred_time: str = Field(
        default="",
        description="Preferred time or window if any (e.g. morning, after 3pm)",
    )
    urgency: str = Field(
        default="normal",
        description=(
            "urgent for active safety/habitability issues "
            "(no heat, flood, burst, gas, downed power); else normal"
        ),
    )
    budget_hint: str = Field(
        default="",
        description="Any budget range the customer mentioned; empty if none",
    )
    access_notes: str = Field(
        default="",
        description="Access constraints, gate codes, best contact window — only if stated",
    )
    missing_fields: list[str] = Field(
        default_factory=list,
        description=(
            "Field names still needed for a cautious ballpark "
            "(e.g. square_feet, location_or_address, job_summary)"
        ),
    )
    rationale: str = Field(default="", description="Brief extraction notes")


class LeadDraftOut(BaseModel):
    estimate_usd: float | None = Field(
        default=None,
        description="Single ballpark total if defensible; else null",
    )
    estimate_low_usd: float | None = Field(
        default=None,
        description="Optional low end of range",
    )
    estimate_high_usd: float | None = Field(
        default=None,
        description="Optional high end of range",
    )
    currency: str = Field(default="USD")
    draft: str = Field(default="", description="Customer-facing estimate email body")
    assumptions: str = Field(
        default="",
        description="Assumptions used (hours, rates, scope) — never invent undisclosed facts",
    )
