"""pydantic-ai agents for doc_request — classify + draft; KB is KnowledgeAgent."""

from __future__ import annotations

from functools import lru_cache

from pydantic_ai import Agent

from .models import DocClassifyOut, DocDraftOut

CLASSIFY_INSTRUCTIONS = """\
You triage inbound messages that usually ask for **business facts or documents** \
(hours, insurance/COI, W-9, policies, pricing sheets, locations, catalogs, licenses, etc.).

You do NOT invent business facts. You decide process and a good search query.

1) Identity: customer_name, customer_email, customer_phone, company_name if present.
2) request_summary — what they want, one sentence.
3) request_category — short free label (hours, insurance, tax_form, pricing_doc, \
   location, policy, other) for analytics — not a hard-coded file path.
4) document_types — list specific artifacts (e.g. COI, W-9, business hours).
5) purpose_or_use — why they need it if stated (vendor onboarding, bid package, …).
6) needed_by — deadline as YYYY-MM-DD when clear, else the customer's phrase.
7) recipient_email — third party to receive the document if different from customer.
8) format_preference — pdf, email copy, link, etc. if stated.
9) needs_kb — exactly:
   - "yes" if answering well requires looking up shop knowledge. Prefer "yes" when unsure.
   - "no" only if empty, spam, or so vague that only a clarification makes sense.
10) kb_query — natural-language query for a knowledge search agent. Describe the topic \
    (e.g. "certificate of insurance COI availability", "business hours"). \
    Never emit filesystem paths.
11) missing_info — anything the customer must still provide (holder name, coverage, …).
12) rationale — short.

Output structured fields only.
"""

DRAFT_INSTRUCTIONS = """\
You write a short, professional customer-facing reply.

You receive the original message, structured classify fields, and knowledge_snippets \
from a retrieval agent.

Rules:
- Use only facts supported by knowledge_snippets (or clearly say you will confirm).
- Restate what they asked for (document_types, purpose, needed_by) when known.
- Do not invent hours, prices, coverage limits, license numbers, or document availability.
- If snippets are empty/irrelevant, say you will check with the office and ask one clear question.
- If recipient_email or missing_info is set, acknowledge / ask as needed.
- Address the customer by name when known. Be concise and sendable after light review.
"""

CLARIFY_INSTRUCTIONS = """\
Knowledge lookup was not useful yet (message too vague). Write a short, polite \
clarification: what do they need (hours, which document, policy topic, deadline, \
certificate holder, etc.)? Use missing_info if provided. Do not invent business facts.
"""


@lru_cache(maxsize=8)
def doc_classify_agent(model: str) -> Agent[None, DocClassifyOut]:
    return Agent(model, output_type=DocClassifyOut, system_prompt=CLASSIFY_INSTRUCTIONS)


@lru_cache(maxsize=8)
def doc_draft_agent(model: str) -> Agent[None, DocDraftOut]:
    return Agent(model, output_type=DocDraftOut, system_prompt=DRAFT_INSTRUCTIONS)


@lru_cache(maxsize=8)
def doc_clarify_agent(model: str) -> Agent[None, DocDraftOut]:
    return Agent(model, output_type=DocDraftOut, system_prompt=CLARIFY_INSTRUCTIONS)
