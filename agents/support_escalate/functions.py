"""support_escalate: AI cheap pass → route → AI strong pass → human gate."""

from __future__ import annotations

import json
import os
from typing import Any

from graphet.register import register

from .ai_agents import esc_cheap_agent, esc_strong_agent
from .models import EscalateResult


def _resolve_model(ctx) -> str:
    return (
        getattr(getattr(ctx, "deps", None), "model", None)
        or os.environ.get("GRAPHET_YAML_MODEL")
        or "openai:gpt-5.4-nano"
    )


def _triage_payload(ctx) -> dict[str, Any]:
    return {
        "customer_name": ctx.state.customer_name,
        "customer_email": ctx.state.customer_email,
        "customer_phone": ctx.state.customer_phone,
        "company_name": ctx.state.company_name,
        "issue_summary": ctx.state.issue_summary,
        "issue_category": ctx.state.issue_category,
        "product_or_service": ctx.state.product_or_service,
        "order_or_ref": ctx.state.order_or_ref,
        "when_started": ctx.state.when_started,
        "location_or_address": ctx.state.location_or_address,
        "desired_outcome": ctx.state.desired_outcome,
        "severity": ctx.state.severity,
        "topics": ctx.state.topics,
        "missing_info": ctx.state.missing_info,
        "cheap_draft": ctx.state.draft,
        "cheap_rationale": ctx.state.note,
    }


@register
async def esc_cheap_pass(ctx) -> None:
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
    out = (await esc_cheap_agent(model).run(prompt)).output
    ctx.state.customer_name = out.customer_name or getattr(ctx.inputs, "customer_name", "") or ""
    ctx.state.customer_email = out.customer_email or getattr(ctx.inputs, "customer_email", "") or ""
    ctx.state.customer_phone = out.customer_phone or getattr(ctx.inputs, "customer_phone", "") or ""
    ctx.state.company_name = out.company_name or ""
    ctx.state.issue_summary = out.issue_summary or ""
    ctx.state.issue_category = out.issue_category or ""
    ctx.state.product_or_service = out.product_or_service or ""
    ctx.state.order_or_ref = out.order_or_ref or ""
    ctx.state.when_started = out.when_started or ""
    ctx.state.location_or_address = out.location_or_address or ""
    ctx.state.desired_outcome = out.desired_outcome or ""
    sev = (out.severity or "normal").strip().lower()
    ctx.state.severity = sev if sev in ("low", "normal", "high") else "normal"
    ctx.state.topics = list(out.topics or [])
    ctx.state.missing_info = list(out.missing_info or [])
    ctx.state.draft = out.draft
    q = (out.quality or "weak").strip().lower()
    ctx.state.quality = "ok" if q == "ok" else "weak"
    ctx.state.note = out.rationale or ""
    # cheap "ok" path can auto-finish without strong/human; weak defaults to human
    ctx.state.still_needs_human = ctx.state.quality != "ok"
    ctx.state.risk_notes = ""


@register
async def esc_strong_pass(ctx) -> None:
    model = _resolve_model(ctx)
    prompt = json.dumps(
        {
            "message": ctx.state.text,
            "triage": _triage_payload(ctx),
        },
        ensure_ascii=False,
    )
    out = (await esc_strong_agent(model).run(prompt)).output
    ctx.state.draft = out.draft
    ctx.state.still_needs_human = bool(out.still_needs_human)
    ctx.state.risk_notes = out.risk_notes or ""
    bits = []
    if out.still_needs_human:
        bits.append("needs_human")
    if out.risk_notes:
        bits.append(out.risk_notes)
    ctx.state.note = (ctx.state.note or "") + (" | " + "; ".join(bits) if bits else "")


@register
async def esc_finish(ctx) -> EscalateResult:
    return EscalateResult(
        result=ctx.state.draft or "",
        quality=ctx.state.quality,
        severity=ctx.state.severity,
        issue_summary=ctx.state.issue_summary,
        issue_category=ctx.state.issue_category,
        still_needs_human=bool(getattr(ctx.state, "still_needs_human", True)),
    )
