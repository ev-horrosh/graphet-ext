"""doc_request: AI classify → KnowledgeAgent → AI draft."""

from __future__ import annotations

import json
import os
from typing import Any

from graphet.register import register
from graphet_ext.knowledge.agent import KnowledgeAgentFactory

from .ai_agents import doc_classify_agent, doc_clarify_agent, doc_draft_agent
from .models import DocRequestResult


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


def _request_payload(ctx) -> dict[str, Any]:
    return {
        "customer_name": ctx.state.customer_name,
        "customer_email": ctx.state.customer_email,
        "customer_phone": ctx.state.customer_phone,
        "company_name": ctx.state.company_name,
        "request_summary": ctx.state.request_summary,
        "request_category": ctx.state.request_category,
        "document_types": ctx.state.document_types,
        "purpose_or_use": ctx.state.purpose_or_use,
        "needed_by": ctx.state.needed_by,
        "recipient_email": ctx.state.recipient_email,
        "format_preference": ctx.state.format_preference,
        "missing_info": ctx.state.missing_info,
        "kb_query": ctx.state.kb_query,
    }


@register
async def doc_classify(ctx) -> None:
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
    out = (await doc_classify_agent(model).run(prompt)).output
    ctx.state.customer_name = out.customer_name or getattr(ctx.inputs, "customer_name", "") or ""
    ctx.state.customer_email = out.customer_email or getattr(ctx.inputs, "customer_email", "") or ""
    ctx.state.customer_phone = out.customer_phone or getattr(ctx.inputs, "customer_phone", "") or ""
    ctx.state.company_name = out.company_name or ""
    ctx.state.request_summary = out.request_summary
    ctx.state.request_category = out.request_category or ""
    ctx.state.document_types = list(out.document_types or [])
    ctx.state.purpose_or_use = out.purpose_or_use or ""
    ctx.state.needed_by = out.needed_by or ""
    ctx.state.recipient_email = out.recipient_email or ""
    ctx.state.format_preference = out.format_preference or ""
    needs = (out.needs_kb or "yes").strip().lower()
    ctx.state.needs_kb = "yes" if needs in ("yes", "true", "y", "1") else "no"
    ctx.state.kb_query = (out.kb_query or out.request_summary or text).strip()
    ctx.state.missing_info = list(out.missing_info or [])


@register
async def doc_load_kb(ctx) -> None:
    """Map→choose→get over packs under kb_root (layout can change freely)."""
    model = _resolve_model(ctx)
    query = (ctx.state.kb_query or ctx.state.request_summary or ctx.state.text or "").strip()
    if not query:
        ctx.state.kb_context = ""
        return
    root = _kb_root(ctx)
    try:
        agent = KnowledgeAgentFactory.from_kb_root(root, model=model, max_concepts=4)
    except ValueError:
        try:
            agent = KnowledgeAgentFactory.okf(root, model=model, max_concepts=4)
        except Exception:
            ctx.state.kb_context = ""
            return
    result = await agent.enrich(query)
    ctx.state.kb_context = result.knowledge_snippets or ""


@register
async def doc_draft(ctx) -> None:
    model = _resolve_model(ctx)
    prompt = json.dumps(
        {
            "original_message": ctx.state.text,
            "request": _request_payload(ctx),
            "knowledge_snippets": ctx.state.kb_context,
        },
        ensure_ascii=False,
    )
    out = (await doc_draft_agent(model).run(prompt)).output
    ctx.state.draft = out.draft


@register
async def doc_draft_clarify(ctx) -> None:
    model = _resolve_model(ctx)
    prompt = json.dumps(
        {
            "original_message": ctx.state.text,
            "request": _request_payload(ctx),
            "missing_info": ctx.state.missing_info,
        },
        ensure_ascii=False,
    )
    out = (await doc_clarify_agent(model).run(prompt)).output
    ctx.state.draft = out.draft


@register
async def doc_finish(ctx) -> DocRequestResult:
    return DocRequestResult(
        result=ctx.state.draft or "",
        request_summary=ctx.state.request_summary,
        request_category=ctx.state.request_category,
        document_types=list(ctx.state.document_types or []),
        missing_info=list(ctx.state.missing_info or []),
    )
