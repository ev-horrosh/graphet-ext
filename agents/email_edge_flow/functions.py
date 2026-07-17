from __future__ import annotations

import json
import os
from dataclasses import asdict
from typing import Any

from graphet.register import register

from .ai_agents import (
    email_extractor_agent,
    email_classifier_agent,
    calculate_agent,
    response_drafter_agent,
    response_finalizer_agent,
)
from .models import AppResult, KnowledgeEnrichment
from graphet_ext.knowledge.agent import KnowledgeAgentFactory


def _resolve_model(provided: str | None) -> str:
    return provided or os.environ.get("GRAPHET_YAML_MODEL", "openai:gpt-5.4-nano")


def _to_dict(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "__dataclass_fields__"):
        return asdict(obj)
    return obj


@register
async def email_extractor(ctx) -> None:
    if not (ctx.inputs.email_raw or "").strip():
        raise ValueError("email_raw input is required")

    model = _resolve_model(getattr(ctx.deps, "model", None))
    prompt = json.dumps(
        {
            "raw_email": ctx.inputs.email_raw,
            "instruction": "Extract sender, subject, intent and other salient details. Preserve raw content in state." ,
        },
        ensure_ascii=False,
    )

    result = await email_extractor_agent(model).run(prompt)
    ctx.state.email_raw = ctx.inputs.email_raw
    ctx.state.email_extraction = result.output


@register
async def email_classifier(ctx) -> None:
    model = _resolve_model(getattr(ctx.deps, "model", None))
    prompt = json.dumps(
        {
            "email_raw": ctx.state.email_raw,
            "email_extraction": _to_dict(ctx.state.email_extraction),
            "notes": "Return EmailClassification plus route_decisions booleans/flags.",
        },
        ensure_ascii=False,
    )
    result = await email_classifier_agent(model).run(prompt)
    ctx.state.classification = result.output.classification
    ctx.state.route_decisions = result.output.route_decisions


@register
async def knowledge_enricher(ctx) -> None:
    model = _resolve_model(getattr(ctx.deps, "model", None))

    # Build query from email extraction and classification
    query_parts = []
    if ctx.state.email_extraction.extracted_details:
        query_parts.append(ctx.state.email_extraction.extracted_details)
    if ctx.state.email_extraction.intent:
        query_parts.append(ctx.state.email_extraction.intent)
    query = " ".join(query_parts) or ctx.state.email_raw

    # Use MultiKnowledgeAgent to query ALL OKF bundles under kb/
    multi_agent = KnowledgeAgentFactory.from_kb_root("kb", model=model, max_concepts=3)
    result = await multi_agent.enrich(query)

    # Convert to state dataclass
    from .models import KnowledgeEnrichment as KEState
    ctx.state.knowledge_enrichment = KEState(
        knowledge_snippets=result.knowledge_snippets,
        needs_knowledge_loading=result.needs_knowledge_loading,
    )


@register
async def email_calculator(ctx) -> None:
    model = _resolve_model(getattr(ctx.deps, "model", None))

    prompt = json.dumps(
        {
            "classification": _to_dict(ctx.state.classification),
            "email_extraction": _to_dict(ctx.state.email_extraction),
            "knowledge_enrichment": _to_dict(ctx.state.knowledge_enrichment),
            "route_decisions": _to_dict(ctx.state.route_decisions),
        },
        ensure_ascii=False,
    )

    result = await calculate_agent(model).run(prompt)
    ctx.state.calculation_results = result.output.calculation_results


@register
async def response_drafter(ctx) -> None:
    model = _resolve_model(getattr(ctx.deps, "model", None))

    prompt = json.dumps(
        {
            "route_decisions": _to_dict(ctx.state.route_decisions),
            "email_extraction": _to_dict(ctx.state.email_extraction),
            "classification": _to_dict(ctx.state.classification),
            "knowledge_enrichment": _to_dict(ctx.state.knowledge_enrichment),
            "calculation_results": _to_dict(ctx.state.calculation_results),
        },
        ensure_ascii=False,
    )

    result = await response_drafter_agent(model).run(prompt)
    ctx.state.draft_email = result.output.draft_email


@register
async def response_finalizer(ctx) -> AppResult:
    model = _resolve_model(getattr(ctx.deps, "model", None))

    prompt = json.dumps(
        {
            "draft_email": _to_dict(ctx.state.draft_email),
            "email_extraction": _to_dict(ctx.state.email_extraction),
            "classification": _to_dict(ctx.state.classification),
        },
        ensure_ascii=False,
    )

    result = await response_finalizer_agent(model).run(prompt)
    ctx.state.final_email = result.output.final_email
    return AppResult(final_email=ctx.state.final_email)
