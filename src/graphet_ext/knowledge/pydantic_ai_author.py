"""OKF author via pydantic-ai (OpenAI) — contractor_quote style.

    Agent("openai:gpt-5.4-nano", output_type=PlanOut, ...)

Needs OPENAI_API_KEY (``.env`` + ``load_env()``) and ``uv sync --extra ai``.
Override: OKF_AUTHOR_MODEL env or constructor.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, RunContext

from graphet_ext.knowledge.author import DocAction, OkfDocProposal, OkfIngestPlan
from graphet_ext.knowledge.okf import OkfKnowledge, concept_id_from_path

DEFAULT_MODEL = os.environ.get("OKF_AUTHOR_MODEL", "openai:gpt-5.4-nano")

_INSTRUCTIONS = """\
You maintain an OKF v0.1 knowledge bundle (markdown + YAML frontmatter).

Rules:
- Concept id = path without .md (e.g. pricing/labor-rates).
- Required type: Playbook | Reference | Note | Policy | …
- Recommended: title, description, tags. No index.md/log.md as concepts.
- Durable facts only; drop small talk.
- mode=update: call knowledge_map first; reuse ids; action=merge when extending.
- mode=bootstrap: topic folders (pricing/, hours/, policy/, …).
Return a structured plan only (host writes files).
"""


class DocOut(BaseModel):
    id: str
    type: str = "Note"
    title: str
    description: str | None = None
    path: str
    tags: list[str] = Field(default_factory=list)
    resource: str | None = None
    action: Literal["create", "upsert", "merge", "skip"] = "upsert"
    body: str
    rationale: str = ""


class PlanOut(BaseModel):
    source_summary: str = ""
    docs: list[DocOut] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


@dataclass
class OkfAgentDeps:
    root: Path
    kb: OkfKnowledge | None = None
    mode: str = "bootstrap"
    default_folder: str = "inbox"


def plan_from_output(out: PlanOut, *, model: str) -> OkfIngestPlan:
    """Map structured agent output → OkfIngestPlan (typed, no getattr)."""
    docs: list[OkfDocProposal] = []
    for item in out.docs:
        path = item.path if item.path.endswith(".md") else f"{item.path}.md"
        try:
            action = DocAction(item.action)
        except ValueError:
            action = DocAction.UPSERT
        docs.append(
            OkfDocProposal(
                id=item.id or concept_id_from_path(path),
                title=item.title or "Untitled",
                body=(item.body or "").strip(),
                path=path,
                type=item.type or "Note",
                description=item.description,
                tags=list(item.tags or []),
                resource=item.resource,
                action=action,
                rationale=item.rationale or "",
            )
        )
    return OkfIngestPlan(
        docs=docs,
        source_summary=out.source_summary or "",
        warnings=list(out.warnings or []),
        model=model,
    )


@lru_cache(maxsize=8)
def okf_author_agent(model: str = DEFAULT_MODEL) -> Agent[OkfAgentDeps, PlanOut]:
    agent: Agent[OkfAgentDeps, PlanOut] = Agent(
        model,
        output_type=PlanOut,
        deps_type=OkfAgentDeps,
        system_prompt=_INSTRUCTIONS,
    )

    @agent.tool
    async def knowledge_map(ctx: RunContext[OkfAgentDeps]) -> str:
        """Progressive map (ids/paths only)."""
        kb = ctx.deps.kb
        if kb is None:
            root = ctx.deps.root
            if root.is_dir() and any(root.rglob("*.md")):
                kb = OkfKnowledge(root)
                ctx.deps.kb = kb
            else:
                return "Knowledge map: (empty)"
        return await kb.progressive_map()

    @agent.tool
    async def open_concept(ctx: RunContext[OkfAgentDeps], concept_id: str) -> str:
        """Open one concept body (use sparingly)."""
        kb = ctx.deps.kb
        if kb is None:
            return f"(no bundle; {concept_id})"
        chunk = await kb.get(concept_id)
        if chunk is None:
            return f"(not found: {concept_id})"
        text = chunk.text[:4000]
        return f"# {chunk.title}\nid={chunk.id}\n\n{text}"

    return agent


class PydanticAiKnowledgeAuthor:
    """KnowledgeAuthor backed by pydantic-ai + OpenAI."""

    def __init__(self, *, model: str | None = None) -> None:
        self.model = model or DEFAULT_MODEL

    async def propose(
        self,
        text: str,
        *,
        existing: OkfKnowledge | None = None,
        default_folder: str = "inbox",
        mode: Literal["bootstrap", "update"] = "bootstrap",
    ) -> OkfIngestPlan:
        root = existing.root if existing is not None else Path(".")
        deps = OkfAgentDeps(
            root=Path(root),
            kb=existing,
            mode=mode,
            default_folder=default_folder,
        )
        prompt = (
            f"mode: {mode}\ndefault_folder: {default_folder}\n"
            f"bundle_root: {deps.root}\n\n"
            f"source_text:\n{text.strip()}\n"
        )
        result = await okf_author_agent(self.model).run(prompt, deps=deps)
        return plan_from_output(result.output, model=self.model)
