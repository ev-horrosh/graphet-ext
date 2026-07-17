"""booking_request: AI structured extract + KnowledgeAgent + AI draft."""

from __future__ import annotations

import json
import os
from typing import Any

from graphet.register import register
from graphet_ext.knowledge.agent import KnowledgeAgentFactory

from .ai_agents import book_clarify_agent, book_confirm_agent, book_extract_agent
from .models import BookingExtractOut, BookingResult


def _resolve_model(ctx) -> str:
    return (
        getattr(getattr(ctx, "deps", None), "model", None)
        or os.environ.get("GRAPHET_YAML_MODEL")
        or "openai:gpt-5.4-nano"
    )


def _kb_root(ctx) -> str:
    deps = getattr(ctx, "deps", None)
    if deps is not None:
        if getattr(deps, "kb_root", None):
            return str(deps.kb_root)
        settings = getattr(deps, "settings", None)
        if settings is not None and getattr(settings, "kb_root", None):
            return str(settings.kb_root)
    return os.environ.get("GRAPHET_KB_ROOT") or "kb"


def _apply_extract(ctx, out: BookingExtractOut) -> None:
    # Prefer message extract; fall back to channel-supplied input
    ctx.state.customer_name = out.customer_name or getattr(ctx.inputs, "customer_name", "") or ""
    ctx.state.customer_email = out.customer_email or getattr(ctx.inputs, "customer_email", "") or ""
    ctx.state.customer_phone = out.customer_phone or getattr(ctx.inputs, "customer_phone", "") or ""
    ctx.state.event_name = out.event_name or ""
    ctx.state.service_type = out.service_type or ""
    ctx.state.location_or_address = out.location_or_address or ""
    ctx.state.party_size = out.party_size
    ctx.state.preferred_date = out.preferred_date or ""
    ctx.state.preferred_time = out.preferred_time or ""
    ctx.state.preferred_timezone = out.preferred_timezone or ""
    ctx.state.duration_minutes = out.duration_minutes
    ctx.state.flexibility = out.flexibility or ""
    c = (out.clarity or "unclear").strip().lower()
    ctx.state.clarity = "clear" if c == "clear" else "unclear"
    ctx.state.missing_fields = list(out.missing_fields or [])
    ctx.state.notes = out.service_summary or out.rationale or ""


def _booking_payload(ctx) -> dict[str, Any]:
    return {
        "customer_name": ctx.state.customer_name,
        "customer_email": ctx.state.customer_email,
        "customer_phone": ctx.state.customer_phone,
        "event_name": ctx.state.event_name,
        "service_type": ctx.state.service_type,
        "location_or_address": ctx.state.location_or_address,
        "party_size": ctx.state.party_size,
        "preferred_date": ctx.state.preferred_date,
        "preferred_time": ctx.state.preferred_time,
        "preferred_timezone": ctx.state.preferred_timezone,
        "duration_minutes": ctx.state.duration_minutes,
        "flexibility": ctx.state.flexibility,
        "clarity": ctx.state.clarity,
        "missing_fields": ctx.state.missing_fields,
        "notes": ctx.state.notes,
    }


@register
async def book_extract(ctx) -> None:
    text = (getattr(ctx.inputs, "text", "") or "").strip()
    if not text:
        raise ValueError("input.text is required")
    ctx.state.text = text
    model = _resolve_model(ctx)
    prompt = json.dumps(
        {
            "message": text,
            "channel_customer_name": getattr(ctx.inputs, "customer_name", ""),
            "channel_customer_email": getattr(ctx.inputs, "customer_email", ""),
            "channel_customer_phone": getattr(ctx.inputs, "customer_phone", ""),
        },
        ensure_ascii=False,
    )
    out = (await book_extract_agent(model).run(prompt)).output
    _apply_extract(ctx, out)


@register
async def book_load_hours(ctx) -> None:
    """Knowledge agent: hours / availability policies (semantic, not file paths)."""
    model = _resolve_model(ctx)
    query = (
        "business hours schedule open closed appointment availability "
        f"{ctx.state.service_type or ''} {ctx.state.preferred_date or ''} "
        f"{ctx.state.preferred_time or ''}"
    ).strip()
    try:
        agent = KnowledgeAgentFactory.from_kb_root(
            _kb_root(ctx), model=model, max_concepts=3
        )
        result = await agent.enrich(query)
        ctx.state.hours_blurb = result.knowledge_snippets or ""
    except Exception:
        ctx.state.hours_blurb = ""


@register
async def book_draft_confirm(ctx) -> None:
    model = _resolve_model(ctx)
    prompt = json.dumps(
        {
            "message": ctx.state.text,
            "booking": _booking_payload(ctx),
            "hours_knowledge": ctx.state.hours_blurb,
        },
        ensure_ascii=False,
    )
    out = (await book_confirm_agent(model).run(prompt)).output
    ctx.state.draft = out.draft


@register
async def book_draft_clarify(ctx) -> None:
    model = _resolve_model(ctx)
    prompt = json.dumps(
        {
            "message": ctx.state.text,
            "booking": _booking_payload(ctx),
            "missing_fields": ctx.state.missing_fields,
        },
        ensure_ascii=False,
    )
    out = (await book_clarify_agent(model).run(prompt)).output
    ctx.state.draft = out.draft


@register
async def book_finish(ctx) -> BookingResult:
    return BookingResult(
        result=ctx.state.draft or "",
        event_name=ctx.state.event_name,
        preferred_date=ctx.state.preferred_date,
        preferred_time=ctx.state.preferred_time,
        clarity=ctx.state.clarity,
        missing_fields=list(ctx.state.missing_fields or []),
    )
