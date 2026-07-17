"""AI agents for booking_request — precise structured extract + grounded drafts."""

from __future__ import annotations

from functools import lru_cache

from pydantic_ai import Agent

from .models import BookingDraftOut, BookingExtractOut

EXTRACT_INSTRUCTIONS = """\
You extract **structured booking / appointment intent** from a customer message \
for a generic service business (trade, clinic, shop, consult — not one industry).

Fill every field you can from the text. Leave strings empty or null when unknown. \
**Never invent** dates, times, names, phones, or addresses that are not supported.

Fields:
- customer_name, customer_email, customer_phone
- event_name: short label for the visit (furnace check, install consult, …)
- service_type: repair | install | maintenance | consult | estimate | other/short free text
- location_or_address, party_size
- preferred_date: prefer YYYY-MM-DD only when the calendar day is unambiguous relative \
  to "today" if provided in the payload; otherwise keep the customer's phrase \
  (e.g. "next Tuesday") or leave empty
- preferred_time: clock time, range, or words like morning/afternoon/evening
- preferred_timezone, duration_minutes, flexibility
- clarity: "clear" if enough to propose a hold (usable date and/or time window, or \
  clear emergency same-day signal); "unclear" otherwise
- missing_fields: names of fields still required for a confident hold
- service_summary, rationale

clarity must be exactly "clear" or "unclear".
"""

CONFIRM_INSTRUCTIONS = """\
Draft a short confirmation-style reply (not a hard calendar booking).

You receive structured booking fields plus hours_knowledge from a knowledge agent.

Rules:
- Restate the key booking details you have: who, event_name, date, time, location.
- Propose holding the requested window only as "we will confirm a tech / slot".
- Use hours_knowledge for open hours; do not invent hours if snippets are empty.
- If missing_fields is non-empty, gently note what you still need.
- No fake confirmation numbers. Invite a call for true emergencies.
"""

CLARIFY_INSTRUCTIONS = """\
The extraction step marked this booking as unclear. Write a short, polite message \
asking only for the missing details listed in missing_fields (date, time window, \
name, phone, address, service type, etc.). Do not invent shop hours or open slots.
Keep it brief and easy to reply to.
"""


@lru_cache(maxsize=8)
def book_extract_agent(model: str) -> Agent[None, BookingExtractOut]:
    return Agent(model, output_type=BookingExtractOut, system_prompt=EXTRACT_INSTRUCTIONS)


@lru_cache(maxsize=8)
def book_confirm_agent(model: str) -> Agent[None, BookingDraftOut]:
    return Agent(model, output_type=BookingDraftOut, system_prompt=CONFIRM_INSTRUCTIONS)


@lru_cache(maxsize=8)
def book_clarify_agent(model: str) -> Agent[None, BookingDraftOut]:
    return Agent(model, output_type=BookingDraftOut, system_prompt=CLARIFY_INSTRUCTIONS)
