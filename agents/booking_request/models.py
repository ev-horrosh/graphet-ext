"""Models for booking_request — structured booking fields (generic service SMB)."""

from __future__ import annotations

from dataclasses import dataclass, field

from graphet.register import register_model
from pydantic import BaseModel, Field


@register_model
@dataclass
class BookingInput:
    """Inbound message (email body, form, SMS, chat)."""

    text: str = ""
    # Optional channel-supplied identity (webhook may fill these)
    customer_name: str = ""
    customer_email: str = ""
    customer_phone: str = ""


@register_model
@dataclass
class BookingState:
    text: str = ""
    # Identity
    customer_name: str = ""
    customer_email: str = ""
    customer_phone: str = ""
    # What / where
    event_name: str = ""  # short label, e.g. "furnace check", "install consult"
    service_type: str = ""  # category if stated
    location_or_address: str = ""
    party_size: int | None = None  # people/units if relevant
    # When
    preferred_date: str = ""  # ISO date YYYY-MM-DD if known, else natural language kept
    preferred_time: str = ""  # e.g. "09:00", "morning", "14:30-16:00"
    preferred_timezone: str = ""  # e.g. America/New_York if known
    duration_minutes: int | None = None
    flexibility: str = ""  # e.g. "any weekday after 2pm"
    # Routing + reply
    clarity: str = "unclear"  # clear | unclear
    missing_fields: list[str] = field(default_factory=list)
    hours_blurb: str = ""
    draft: str = ""
    notes: str = ""


@register_model
@dataclass
class BookingResult:
    result: str = ""
    event_name: str = ""
    preferred_date: str = ""
    preferred_time: str = ""
    clarity: str = ""
    missing_fields: list[str] = field(default_factory=list)


class BookingExtractOut(BaseModel):
    """Structured booking intent from free text — do not invent missing values."""

    customer_name: str = Field(
        default="",
        description="Customer or contact name if stated or implied in the message",
    )
    customer_email: str = Field(default="", description="Email if present in the message")
    customer_phone: str = Field(default="", description="Phone if present")
    event_name: str = Field(
        default="",
        description="Short name for the visit/event (e.g. furnace check, consult, estimate)",
    )
    service_type: str = Field(
        default="",
        description="Service category if clear (repair, install, maintenance, consult, other)",
    )
    location_or_address: str = Field(
        default="",
        description="Site address or area if given; empty if not",
    )
    party_size: int | None = Field(
        default=None,
        description="Number of people/units if relevant; null if unknown",
    )
    preferred_date: str = Field(
        default="",
        description="Preferred date as YYYY-MM-DD when unambiguous; else natural phrase (e.g. next Tuesday) or empty",
    )
    preferred_time: str = Field(
        default="",
        description="Preferred time or window (e.g. 09:00, morning, 14:00-16:00)",
    )
    preferred_timezone: str = Field(
        default="",
        description="IANA timezone if stated; else empty",
    )
    duration_minutes: int | None = Field(
        default=None,
        description="Requested duration in minutes if stated; null if unknown",
    )
    flexibility: str = Field(
        default="",
        description="Other acceptable windows or constraints in the customer's words",
    )
    clarity: str = Field(
        default="unclear",
        description=(
            'Route key: "clear" if there is enough to propose a hold '
            "(at least a usable date or time window OR a same-day emergency signal); "
            '"unclear" if scheduling cannot proceed without asking'
        ),
    )
    missing_fields: list[str] = Field(
        default_factory=list,
        description="Field names still needed (e.g. preferred_date, preferred_time, location_or_address, customer_name)",
    )
    service_summary: str = Field(
        default="",
        description="One-sentence summary of the request",
    )
    rationale: str = Field(default="", description="Brief why clarity was chosen")


class BookingDraftOut(BaseModel):
    draft: str = Field(default="", description="Customer-facing message body")
