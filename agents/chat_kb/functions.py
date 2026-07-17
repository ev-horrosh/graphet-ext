"""chat_kb steps: KnowledgeAgent → code-execution calc → grounded reply."""

from __future__ import annotations

import json
import os

from graphet.register import register
from graphet_ext.knowledge.agent import KnowledgeAgentFactory

from .ai_agents import chat_calculate_agent, chat_reply_agent
from .models import ChatResult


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


@register
async def chat_load_kb(ctx) -> None:
    text = (getattr(ctx.inputs, "text", "") or "").strip()
    if not text:
        raise ValueError("input.text is required")
    ctx.state.text = text
    ctx.state.session_id = getattr(ctx.inputs, "session_id", "") or ""
    ctx.state.history_blurb = getattr(ctx.inputs, "history_blurb", "") or ""
    ctx.state.kb_query = text

    model = _resolve_model(ctx)
    root = _kb_root(ctx)
    try:
        agent = KnowledgeAgentFactory.from_kb_root(root, model=model, max_concepts=4)
        result = await agent.enrich(text)
        ctx.state.kb_context = result.knowledge_snippets or ""
    except Exception:
        # Empty KB or missing packs — later steps still run
        ctx.state.kb_context = ""


@register
async def chat_calculate(ctx) -> None:
    """Count / sum / qty×rate via CodeExecutionTool (not mental math)."""
    model = _resolve_model(ctx)
    prompt = json.dumps(
        {
            "user_message": ctx.state.text,
            "history": ctx.state.history_blurb,
            "knowledge_snippets": ctx.state.kb_context,
            "instruction": (
                "If any counting, summing, totals, tax, discount, or quantity×rate "
                "is needed, use the code execution tool. Otherwise return empty results."
            ),
        },
        ensure_ascii=False,
    )
    out = (await chat_calculate_agent(model).run(prompt)).output
    ctx.state.calculation_results = out.calculation_results or ""
    ctx.state.calculation_notes = out.calculation_notes or ""
    ctx.state.used_calculation = bool(out.used_calculation)


@register
async def chat_reply(ctx) -> None:
    model = _resolve_model(ctx)
    prompt = json.dumps(
        {
            "user_message": ctx.state.text,
            "history": ctx.state.history_blurb,
            "knowledge_snippets": ctx.state.kb_context,
            "calculation_results": ctx.state.calculation_results,
            "calculation_notes": ctx.state.calculation_notes,
            "used_calculation": ctx.state.used_calculation,
        },
        ensure_ascii=False,
    )
    out = (await chat_reply_agent(model).run(prompt)).output
    ctx.state.reply = out.reply or ""
    ctx.state.used_knowledge = bool(out.used_knowledge)


@register
async def chat_finish(ctx) -> ChatResult:
    return ChatResult(
        result=ctx.state.reply or "",
        session_id=ctx.state.session_id,
        used_knowledge=bool(ctx.state.used_knowledge),
        used_calculation=bool(ctx.state.used_calculation),
        calculation_notes=ctx.state.calculation_notes or "",
    )
