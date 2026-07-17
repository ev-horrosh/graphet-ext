"""Models for doc_request — AI classify + KnowledgeAgent + draft."""

from __future__ import annotations

from dataclasses import dataclass, field

from graphet.register import register_model
from pydantic import BaseModel, Field


@register_model
@dataclass
class DocRequestInput:
    """Inbound message asking for business facts or documents."""

    text: str = ""
    customer_name: str = ""
    customer_email: str = ""
    customer_phone: str = ""


@register_model
@dataclass
class DocRequestState:
    text: str = ""
    # Identity
    customer_name: str = ""
    customer_email: str = ""
    customer_phone: str = ""
    company_name: str = ""
    # What they want
    request_summary: str = ""
    request_category: str = ""  # free label from AI (hours, insurance, tax_form, …)
    document_types: list[str] = field(default_factory=list)
    purpose_or_use: str = ""  # why they need it, if stated
    needed_by: str = ""  # deadline phrase or date if stated
    recipient_email: str = ""  # third party to send to, if different
    format_preference: str = ""  # pdf, email copy, link, …
    # Routing + KB
    needs_kb: str = "yes"  # yes | no
    kb_query: str = ""
    kb_context: str = ""
    draft: str = ""
    missing_info: list[str] = field(default_factory=list)


@register_model
@dataclass
class DocRequestResult:
    result: str = ""
    request_summary: str = ""
    request_category: str = ""
    document_types: list[str] = field(default_factory=list)
    missing_info: list[str] = field(default_factory=list)


class DocClassifyOut(BaseModel):
    """Structured document/info request — do not invent business facts."""

    customer_name: str = Field(default="", description="Name if present in the message")
    customer_email: str = Field(default="", description="Email if present")
    customer_phone: str = Field(default="", description="Phone if present")
    company_name: str = Field(
        default="",
        description="Company or org name if stated",
    )
    request_summary: str = Field(
        default="",
        description="One sentence: what the customer is asking for",
    )
    request_category: str = Field(
        default="",
        description=(
            "Short free label for analytics "
            "(e.g. hours, insurance, tax_form, pricing_doc, location, policy, other)"
        ),
    )
    document_types: list[str] = Field(
        default_factory=list,
        description="Specific artifacts requested (COI, W-9, hours, catalog, license, …)",
    )
    purpose_or_use: str = Field(
        default="",
        description="Why they need it if stated (vendor onboarding, bid, audit, …)",
    )
    needed_by: str = Field(
        default="",
        description="Deadline as YYYY-MM-DD when clear, else natural phrase, else empty",
    )
    recipient_email: str = Field(
        default="",
        description="Third-party email to send the document to, if different from customer",
    )
    format_preference: str = Field(
        default="",
        description="Preferred format if stated (pdf, email, portal link, fax, …)",
    )
    needs_kb: str = Field(
        default="yes",
        description=(
            'Route key: "yes" if business knowledge lookup is needed; '
            '"no" only if message is empty/spam/too vague to form a search query'
        ),
    )
    kb_query: str = Field(
        default="",
        description=(
            "Natural-language search query for the knowledge agent "
            "(topic description, not a filesystem path)"
        ),
    )
    missing_info: list[str] = Field(
        default_factory=list,
        description=(
            "What you still need from the customer "
            "(e.g. certificate holder name, coverage amount, which document)"
        ),
    )
    rationale: str = Field(default="", description="Brief why needs_kb was chosen")


class DocDraftOut(BaseModel):
    draft: str = Field(default="", description="Customer-facing reply body")
