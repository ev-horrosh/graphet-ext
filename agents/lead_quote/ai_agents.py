"""AI agents for lead_quote — precise job extract + grounded estimate draft."""

from __future__ import annotations

from functools import lru_cache

from pydantic_ai import Agent

from .models import LeadDraftOut, LeadExtractOut

EXTRACT_INSTRUCTIONS = """\
You parse **service / contractor web leads** into structured fields for quoting. \
Domain is generic (any trade or local service shop) — use free labels, not a fixed enum.

Fill only what the text supports. Prefer null/empty over guessing measurements or scope.

Fields:
- customer_name, customer_email, customer_phone, company_name
- job_type: short free category (install, repair, maintenance, remodel, …)
- job_summary: one or two sentences of the work
- site_type: residential | commercial | other if clear
- location_or_address, square_feet, quantity_or_units (null if unknown)
- preferred_date: YYYY-MM-DD when unambiguous, else the customer's phrase
- preferred_time: window if any
- urgency: urgent for no heat, flood, burst, gas smell, active hazard; else normal
- budget_hint, access_notes — only if stated
- missing_fields: field names still needed for a cautious ballpark
- rationale: short

Do not invent site size, address, or scope not in the message.
"""

REPAIR_INSTRUCTIONS = """\
Previous extraction was incomplete. Re-read the lead and fill missing fields only when \
the text supports it. Leave square_feet / quantity_or_units null if truly absent; \
list missing_fields. Do not invent numbers or addresses.
"""

DRAFT_INSTRUCTIONS = """\
You draft a short, professional **ballpark estimate** email for a local service shop.

You receive structured job fields and optional pricing_notes from a knowledge agent.

Rules:
- Restate key job facts you have (type, size, location, timing, urgency).
- Use pricing_notes for rates/fees when present; otherwise avoid fake firm prices — \
  use cautious language and invite a site visit.
- estimate_usd / low / high: set only if defensible from notes + job size; else null.
- Never promise exact final pricing. Mention assumptions briefly.
- Address the customer by name when known. Sign as "— Shop" if no brand given.
"""

REVISE_INSTRUCTIONS = """\
Revise the estimate email after owner rejection. Keep consistency with job fields and \
pricing_notes. Improve clarity, caution, and professionalism.
"""


@lru_cache(maxsize=8)
def lead_extract_agent(model: str) -> Agent[None, LeadExtractOut]:
    return Agent(model, output_type=LeadExtractOut, system_prompt=EXTRACT_INSTRUCTIONS)


@lru_cache(maxsize=8)
def lead_repair_agent(model: str) -> Agent[None, LeadExtractOut]:
    return Agent(model, output_type=LeadExtractOut, system_prompt=REPAIR_INSTRUCTIONS)


@lru_cache(maxsize=8)
def lead_draft_agent(model: str) -> Agent[None, LeadDraftOut]:
    return Agent(model, output_type=LeadDraftOut, system_prompt=DRAFT_INSTRUCTIONS)


@lru_cache(maxsize=8)
def lead_revise_agent(model: str) -> Agent[None, LeadDraftOut]:
    return Agent(model, output_type=LeadDraftOut, system_prompt=REVISE_INSTRUCTIONS)
