"""lead_quote: AI structured extract + KnowledgeAgent pricing + AI draft/revise."""

from __future__ import annotations

import json
import os
from typing import Any

from graphet.register import register
from graphet_ext.knowledge.agent import KnowledgeAgentFactory

from .ai_agents import (
    lead_draft_agent,
    lead_extract_agent,
    lead_repair_agent,
    lead_revise_agent,
)
from .models import LeadExtractOut, LeadQuoteResult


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


def _apply_extract(ctx, out: LeadExtractOut) -> None:
    ctx.state.customer_name = out.customer_name or getattr(ctx.inputs, "customer_name", "") or ""
    ctx.state.customer_email = out.customer_email or getattr(ctx.inputs, "customer_email", "") or ""
    ctx.state.customer_phone = out.customer_phone or getattr(ctx.inputs, "customer_phone", "") or ""
    ctx.state.company_name = out.company_name or ""
    ctx.state.job_type = (out.job_type or "").strip() or "general"
    ctx.state.job_summary = out.job_summary or ""
    ctx.state.site_type = out.site_type or ""
    ctx.state.location_or_address = out.location_or_address or ""
    ctx.state.square_feet = out.square_feet
    ctx.state.quantity_or_units = out.quantity_or_units
    ctx.state.preferred_date = out.preferred_date or ""
    ctx.state.preferred_time = out.preferred_time or ""
    urg = (out.urgency or "normal").strip().lower()
    ctx.state.urgency = "urgent" if urg == "urgent" else "normal"
    ctx.state.budget_hint = out.budget_hint or ""
    ctx.state.access_notes = out.access_notes or ""
    ctx.state.missing_fields = list(out.missing_fields or [])
    ctx.state.note = out.job_summary or out.rationale or ctx.state.note


def _job_payload(ctx) -> dict[str, Any]:
    return {
        "customer_name": ctx.state.customer_name,
        "customer_email": ctx.state.customer_email,
        "customer_phone": ctx.state.customer_phone,
        "company_name": ctx.state.company_name,
        "job_type": ctx.state.job_type,
        "job_summary": ctx.state.job_summary,
        "site_type": ctx.state.site_type,
        "location_or_address": ctx.state.location_or_address,
        "square_feet": ctx.state.square_feet,
        "quantity_or_units": ctx.state.quantity_or_units,
        "preferred_date": ctx.state.preferred_date,
        "preferred_time": ctx.state.preferred_time,
        "urgency": ctx.state.urgency,
        "budget_hint": ctx.state.budget_hint,
        "access_notes": ctx.state.access_notes,
        "missing_fields": ctx.state.missing_fields,
        "lead_text": ctx.state.text,
    }


@register
async def lead_extract_fields(ctx) -> None:
    text = (getattr(ctx.inputs, "text", "") or "").strip()
    if not text:
        raise ValueError("input.text is required")
    ctx.state.text = text
    model = _resolve_model(ctx)
    prompt = json.dumps(
        {
            "lead_text": text,
            "channel_customer_name": getattr(ctx.inputs, "customer_name", ""),
            "channel_customer_email": getattr(ctx.inputs, "customer_email", ""),
            "channel_customer_phone": getattr(ctx.inputs, "customer_phone", ""),
            "source": getattr(ctx.inputs, "source", ""),
        },
        ensure_ascii=False,
    )
    out = (await lead_extract_agent(model).run(prompt)).output
    _apply_extract(ctx, out)


@register
async def lead_validate_fields(ctx) -> bool:
    """Structural gate: usable job description and a size or unit count."""
    has_job = bool((ctx.state.job_type or "").strip() or (ctx.state.job_summary or "").strip())
    has_size = (
        (ctx.state.square_feet is not None and ctx.state.square_feet > 0)
        or (ctx.state.quantity_or_units is not None and ctx.state.quantity_or_units > 0)
    )
    return has_job and has_size


@register
async def lead_repair_fields(ctx) -> None:
    model = _resolve_model(ctx)
    prompt = json.dumps(
        {
            "lead_text": ctx.state.text,
            "previous": _job_payload(ctx),
            "note": "Fill missing fields only if the text supports them.",
        },
        ensure_ascii=False,
    )
    out = (await lead_repair_agent(model).run(prompt)).output
    _apply_extract(ctx, out)


@register
async def lead_draft_quote(ctx) -> None:
    model = _resolve_model(ctx)
    query = (
        f"labor rates pricing estimate packages {ctx.state.job_type or ''} "
        f"{ctx.state.site_type or ''} "
        f"{'urgent dispatch emergency' if ctx.state.urgency == 'urgent' else ''}"
    ).strip()
    try:
        kb = KnowledgeAgentFactory.from_kb_root(
            _kb_root(ctx), model=model, max_concepts=3
        )
        enriched = await kb.enrich(query)
        ctx.state.pricing_notes = enriched.knowledge_snippets or ""
    except Exception:
        ctx.state.pricing_notes = ""

    prompt = json.dumps(
        {
            "job": _job_payload(ctx),
            "pricing_notes": ctx.state.pricing_notes,
        },
        ensure_ascii=False,
    )
    out = (await lead_draft_agent(model).run(prompt)).output
    ctx.state.draft = out.draft
    ctx.state.estimate_usd = out.estimate_usd
    ctx.state.estimate_low_usd = out.estimate_low_usd
    ctx.state.estimate_high_usd = out.estimate_high_usd
    ctx.state.currency = out.currency or "USD"
    ctx.state.assumptions = out.assumptions or ""
    if out.assumptions:
        ctx.state.note = (ctx.state.note or "") + f" | {out.assumptions}"


@register
async def lead_revise_quote(ctx) -> None:
    model = _resolve_model(ctx)
    prompt = json.dumps(
        {
            "previous_draft": ctx.state.draft,
            "job": _job_payload(ctx),
            "pricing_notes": ctx.state.pricing_notes,
            "instruction": "Owner rejected prior draft; improve clarity and caution.",
        },
        ensure_ascii=False,
    )
    out = (await lead_revise_agent(model).run(prompt)).output
    ctx.state.draft = out.draft
    if out.estimate_usd is not None:
        ctx.state.estimate_usd = out.estimate_usd
    if out.estimate_low_usd is not None:
        ctx.state.estimate_low_usd = out.estimate_low_usd
    if out.estimate_high_usd is not None:
        ctx.state.estimate_high_usd = out.estimate_high_usd
    if out.assumptions:
        ctx.state.assumptions = out.assumptions


@register
async def lead_finish(ctx) -> LeadQuoteResult:
    return LeadQuoteResult(
        result=ctx.state.draft or "",
        estimate_usd=ctx.state.estimate_usd,
        estimate_low_usd=ctx.state.estimate_low_usd,
        estimate_high_usd=ctx.state.estimate_high_usd,
        job_type=ctx.state.job_type,
        job_summary=ctx.state.job_summary,
        urgency=ctx.state.urgency,
        missing_fields=list(ctx.state.missing_fields or []),
    )
