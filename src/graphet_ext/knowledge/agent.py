"""Domain-neutral knowledge agents: map → choose → get on any KnowledgeBackend.

Use for any vertical (email, quotes, support tickets, inventory, policies, …).
Wire from graphet steps via ``KnowledgeAgentFactory`` — not domain-specific helpers.

Supports:
- Retrieval: map→choose→get across OKF, SQLite FTS (vector later)
- Multi-bundle: ``from_kb_root`` / ``from_roots`` for a tree of domain packs
- Optional ingest when the backend exposes ``upsert``
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from pydantic_ai import Agent

from graphet_ext.knowledge.backends import OkfKnowledgeBackend, SqliteKnowledgeBackend
from graphet_ext.knowledge.types import KbChunk, KnowledgeBackend

# Default env model used when callers pass None (same family as workflow tools).
DEFAULT_MODEL = "openai:gpt-5.4-nano"

# Domain-neutral prompts — categories stay generic; still strong at *specific* lookups.
# Callers may override map_prompt / synth_prompt per agent if a vertical needs more.
KNOWLEDGE_MAP_PROMPT = """\
You select which knowledge concepts are worth loading for a query.

You are domain-agnostic. Concepts may be procedures, rules, reference records, \
definitions, entities, places, or any durable facts. Do not assume a particular \
industry or channel (email, chat, ticket, form, etc.).

You will receive:
- A **query** (what the workflow needs to know)
- A **catalog** of concept entries: each has an id, title, and optional short summary \
  (no full bodies yet)

## How to choose

1. Use titles, summaries, and concept ids only.
2. Choose at most {limit} concept **ids** most likely to answer the query.
3. Prefer precision over vague breadth when the query is open-ended.

## Specific lookups (critical)

When the query names a **particular** thing — a product or service name, model, SKU, \
part number, code, person, place, document title, policy name, or other unique label:

1. Prefer catalog entries whose id, title, or summary **matches that name** (exact or \
   close: spelling variants, hyphens, case, partial SKU/model).
2. Prefer the **specific** concept over a broad parent topic when both exist.
3. If several close matches exist, pick the best ones (still ≤ {limit}); mention \
   ambiguity in reasoning.
4. If the named thing does **not** appear in the catalog, do **not** substitute a \
   random related concept. Return an empty chosen_ids list (or only clearly relevant \
   siblings) and say it was not found.

Open-ended queries (no named item): pick the best topical matches; still skip weak ones.

## Output only

- chosen_ids: list of concept ids from the catalog (never invent ids)
- reasoning: one or two short sentences (include “not found” when a named item is missing)
"""

KNOWLEDGE_SYNTH_PROMPT = """\
You turn loaded knowledge concept bodies into a compact brief for a downstream step.

You are domain-agnostic. Treat content as reference material. Do not assume industry \
jargon or a specific channel unless those facts appear in the retrieved text.

You will receive:
- The original **query**
- Full **retrieved content** for concepts that were selected earlier (id, title, body)

## How to synthesize

1. Extract only facts supported by the retrieved content.
2. Prefer concrete, citable details (names, identifiers, numbers, dates, constraints, \
   definitions, availability, prices if present) over vague paraphrase.
3. Note concept ids next to claims when useful for traceability.
4. Do not write a user-facing reply; only a knowledge brief.

## Specific lookups (critical)

When the query asks about a **named** product, service, SKU, code, person, place, or \
similar:

1. Lead with facts about **that** item if present (name/id, key attributes, status).
2. If the retrieved bodies do not contain that named item, say clearly it was **not \
   found in the loaded knowledge** — do not invent a substitute item.
3. If a near-match was loaded (similar name/code), state the match and remaining \
   uncertainty.

## Output

- knowledge_snippets: concise grounding text for the next step (empty if nothing useful)
- needs_knowledge_loading: true only if the query is still unanswered and more or \
  different knowledge would clearly help (including when a named item was not found); \
  false if snippets are sufficient or the available content is simply irrelevant
- Leave chosen_concept_ids and sources empty (the host fills those)

## Hard rules

- Never invent facts, ids, prices, or attributes not in the retrieved content.
- Never invent concept ids or external sources.
"""


class ChooseResult(BaseModel):
    """Result of concept selection (map step). Domain-agnostic."""

    chosen_ids: list[str] = Field(
        default_factory=list,
        description="Concept ids from the catalog only; never invent ids",
    )
    reasoning: str = Field(
        default="",
        description="Brief justification for the selection (or why none were chosen)",
    )


class KnowledgeEnrichment(BaseModel):
    """Structured enrichment written to workflow state by knowledge steps.

    Domain-agnostic: snippets are plain grounding text for any vertical.
    """

    knowledge_snippets: str = Field(
        default="",
        description="Concise grounding text for the next step; empty if nothing useful",
    )
    needs_knowledge_loading: bool = Field(
        default=False,
        description="True if the query is still unanswered and more knowledge would help",
    )
    chosen_concept_ids: list[str] = Field(
        default_factory=list,
        description="Ids of concepts whose bodies were loaded",
    )
    sources: list[str] = Field(
        default_factory=list,
        description="Backend or pack labels that contributed (host-filled)",
    )


class IngestResult(BaseModel):
    """Result of knowledge ingestion."""

    created_ids: list[str] = Field(default_factory=list)
    updated_ids: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    summary: str = ""


def _maybe_await(value: Any) -> Any:
    """Await coroutine results; pass through sync values (backends differ)."""
    if asyncio.iscoroutine(value) or asyncio.isfuture(value):
        return value  # caller must await
    return value


@dataclass
class KnowledgeAgent:
    """Map→choose→get knowledge retrieval for one backend.

    Works with any :class:`KnowledgeBackend` (OKF folder, SQLite FTS, …).
    Domain content lives in the backend; this class stays domain-neutral.
    """

    backend: KnowledgeBackend
    model: str = DEFAULT_MODEL
    max_concepts: int = 5
    label: str = ""  # optional human label (bundle name / path) for merge attribution
    map_prompt: str = KNOWLEDGE_MAP_PROMPT
    synth_prompt: str = KNOWLEDGE_SYNTH_PROMPT
    _choose_agent: Any = field(default=None, init=False, repr=False)
    _synthesize_agent: Any = field(default=None, init=False, repr=False)

    def _ensure_agents(self) -> None:
        """Lazy-build pydantic-ai Agents (avoids API key requirement at import/construct)."""
        if self._choose_agent is None:
            self._choose_agent = Agent(
                self.model,
                output_type=ChooseResult,
                system_prompt=self.map_prompt.format(limit=self.max_concepts),
            )
        if self._synthesize_agent is None:
            self._synthesize_agent = Agent(
                self.model,
                output_type=KnowledgeEnrichment,
                system_prompt=self.synth_prompt,
            )

    async def enrich(
        self,
        query: str,
        *,
        filters: dict[str, Any] | None = None,
        limit: int | None = None,
    ) -> KnowledgeEnrichment:
        """Full map→choose→get pipeline for *query*."""
        limit = limit or self.max_concepts
        source = self.label or getattr(self.backend, "root", None) or type(self.backend).__name__
        source_s = str(source)

        index = await self.backend.index(filters=filters)
        if not index:
            return KnowledgeEnrichment(
                knowledge_snippets="",
                needs_knowledge_loading=False,
                chosen_concept_ids=[],
                sources=[],
            )

        catalog = "\n".join(
            f"- id={e.id!r} | title={e.title!r} | summary={e.summary or '(none)'}"
            for e in index
        )
        self._ensure_agents()
        choose_prompt = (
            f"Query:\n{query}\n\n"
            f"Catalog ({len(index)} concepts; pick at most {limit} ids):\n"
            f"{catalog}\n\n"
            "Return chosen_ids from this catalog only. "
            "If the query names a specific item (product, SKU, code, title, etc.), "
            "prefer exact/near catalog matches for that item; if it is not in the "
            "catalog, return an empty list rather than a weak substitute."
        )
        choose_result = await self._choose_agent.run(choose_prompt)
        chosen_ids = list(choose_result.output.chosen_ids or [])
        if not chosen_ids:
            return KnowledgeEnrichment(
                knowledge_snippets="",
                needs_knowledge_loading=False,
                chosen_concept_ids=[],
                sources=[],
            )

        chunks = await self.backend.get_many(chosen_ids)
        if not chunks:
            return KnowledgeEnrichment(
                knowledge_snippets="",
                needs_knowledge_loading=True,
                chosen_concept_ids=chosen_ids,
                sources=[source_s],
            )

        context = "\n\n".join(
            f"--- concept id={c.id!r} title={c.title!r} ---\n{c.text}" for c in chunks
        )
        synth_prompt = (
            f"Query:\n{query}\n\n"
            f"Retrieved content ({len(chunks)} concept(s)):\n{context}\n\n"
            "Produce knowledge_snippets grounded only in the retrieved content. "
            "If the query names a specific item, foreground facts about that item "
            "or state that it was not found in the loaded knowledge. "
            "Do not draft a user-facing reply."
        )
        synth_result = await self._synthesize_agent.run(synth_prompt)
        out = synth_result.output
        return KnowledgeEnrichment(
            knowledge_snippets=out.knowledge_snippets,
            needs_knowledge_loading=out.needs_knowledge_loading,
            chosen_concept_ids=chosen_ids,
            sources=[source_s],
        )

    async def quick_retrieve(
        self,
        query: str,
        *,
        filters: dict[str, Any] | None = None,
        limit: int | None = None,
    ) -> list[KbChunk]:
        """Direct backend retrieve (skips map→choose LLM)."""
        return await self.backend.retrieve(
            query, limit=limit or self.max_concepts, filters=filters
        )

    async def ingest_text(
        self,
        content: str,
        *,
        id: str | None = None,
        title: str | None = None,
        type: str = "Note",
        tags: list[str] | None = None,
        meta: dict[str, Any] | None = None,
    ) -> IngestResult:
        """Ingest raw text when the backend implements ``upsert``."""
        upsert = getattr(self.backend, "upsert", None)
        if upsert is None:
            return IngestResult(
                errors=[f"Backend {type(self.backend).__name__} does not support ingestion"]
            )

        concept_id = id or "inbox/untitled"
        concept_title = title or concept_id
        try:
            result = upsert(
                concept_id,
                concept_title,
                content,
                type=type,
                tags=tags,
                meta=meta,
            )
            if asyncio.iscoroutine(result):
                await result
            return IngestResult(
                created_ids=[concept_id],
                summary=f"upserted {concept_id}",
            )
        except TypeError:
            # Some backends use keyword-only or different signatures
            try:
                result = upsert(
                    id=concept_id,
                    title=concept_title,
                    body=content,
                    type=type,
                    tags=tags,
                    meta=meta,
                )
                if asyncio.iscoroutine(result):
                    await result
                return IngestResult(created_ids=[concept_id], summary=f"upserted {concept_id}")
            except Exception as exc:
                return IngestResult(errors=[str(exc)])
        except Exception as exc:
            return IngestResult(errors=[str(exc)])


@dataclass
class MultiKnowledgeAgent:
    """Fan-out enrich across several domain agents; merge snippets.

    Typical use: one agent per OKF pack under ``kb/`` (faq, pricing, policies, …).
    """

    agents: list[KnowledgeAgent] = field(default_factory=list)

    async def enrich(
        self,
        query: str,
        *,
        filters: dict[str, Any] | None = None,
        limit: int | None = None,
    ) -> KnowledgeEnrichment:
        if not self.agents:
            return KnowledgeEnrichment()

        results = await asyncio.gather(
            *[a.enrich(query, filters=filters, limit=limit) for a in self.agents],
            return_exceptions=True,
        )

        all_snippets: list[str] = []
        all_ids: list[str] = []
        all_sources: list[str] = []
        needs_loading = False
        for r in results:
            if isinstance(r, KnowledgeEnrichment):
                if r.knowledge_snippets:
                    all_snippets.append(r.knowledge_snippets)
                all_ids.extend(r.chosen_concept_ids)
                all_sources.extend(r.sources)
                needs_loading = needs_loading or r.needs_knowledge_loading
            elif isinstance(r, Exception):
                all_snippets.append(f"[Error: {r}]")

        return KnowledgeEnrichment(
            knowledge_snippets="\n\n---\n\n".join(all_snippets),
            needs_knowledge_loading=needs_loading,
            chosen_concept_ids=list(dict.fromkeys(all_ids)),
            sources=list(dict.fromkeys(all_sources)),
        )

    async def quick_retrieve(
        self,
        query: str,
        *,
        filters: dict[str, Any] | None = None,
        limit: int | None = None,
    ) -> list[KbChunk]:
        """Retrieve from every agent; concatenate (bounded by limit each)."""
        chunks: list[KbChunk] = []
        for a in self.agents:
            chunks.extend(
                await a.quick_retrieve(query, filters=filters, limit=limit)
            )
        return chunks


class KnowledgeAgentFactory:
    """Build domain-neutral knowledge agents for any backend / bundle tree.

    Prefer these entry points from workflow steps::

        # Single OKF pack (any domain folder)
        agent = KnowledgeAgentFactory.okf("kb/pricing", model=model)

        # All packs under a root (faq, catalog, policies, …)
        multi = KnowledgeAgentFactory.from_kb_root("kb", model=model)

        # Explicit multi-domain list
        multi = KnowledgeAgentFactory.from_roots(
            ["kb/policies", "kb/pricing"], model=model
        )

        # Already have a backend
        agent = KnowledgeAgentFactory.from_backend(my_backend, model=model)

        result = await multi.enrich(query)
        ctx.state.knowledge_snippets = result.knowledge_snippets
    """

    @staticmethod
    def from_backend(
        backend: KnowledgeBackend,
        *,
        model: str = DEFAULT_MODEL,
        max_concepts: int = 5,
        label: str = "",
        map_prompt: str = KNOWLEDGE_MAP_PROMPT,
        synth_prompt: str = KNOWLEDGE_SYNTH_PROMPT,
    ) -> KnowledgeAgent:
        """Wrap any KnowledgeBackend."""
        return KnowledgeAgent(
            backend=backend,
            model=model,
            max_concepts=max_concepts,
            label=label,
            map_prompt=map_prompt,
            synth_prompt=synth_prompt,
        )

    @staticmethod
    def okf(
        root: str | Path,
        *,
        model: str = DEFAULT_MODEL,
        max_concepts: int = 5,
        label: str | None = None,
        **backend_kwargs: Any,
    ) -> KnowledgeAgent:
        """Agent over one OKF bundle directory (any domain)."""
        root_p = Path(root)
        backend = OkfKnowledgeBackend(root=root_p, **backend_kwargs)
        return KnowledgeAgent(
            backend=backend,
            model=model,
            max_concepts=max_concepts,
            label=label or root_p.name,
        )

    @staticmethod
    def sqlite(
        db_path: str | Path,
        *,
        model: str = DEFAULT_MODEL,
        max_concepts: int = 5,
        label: str | None = None,
        **backend_kwargs: Any,
    ) -> KnowledgeAgent:
        """Agent over a SQLite FTS knowledge store."""
        backend = SqliteKnowledgeBackend(db_path=db_path, **backend_kwargs)
        return KnowledgeAgent(
            backend=backend,
            model=model,
            max_concepts=max_concepts,
            label=label or str(db_path),
        )

    @staticmethod
    def vector(
        db_path: str | Path,
        *,
        model: str = DEFAULT_MODEL,
        max_concepts: int = 5,
        **backend_kwargs: Any,
    ) -> KnowledgeAgent:
        """Vector backend — not implemented yet."""
        raise NotImplementedError(
            "Vector backend not yet implemented; use okf() or sqlite() for now"
        )

    @staticmethod
    def multi(*agents: KnowledgeAgent) -> MultiKnowledgeAgent:
        """Combine several domain agents for cross-pack search."""
        return MultiKnowledgeAgent(agents=list(agents))

    @classmethod
    def from_roots(
        cls,
        roots: list[str | Path],
        *,
        model: str = DEFAULT_MODEL,
        max_concepts: int = 3,
        **backend_kwargs: Any,
    ) -> MultiKnowledgeAgent:
        """One OKF agent per explicit root path (ordered)."""
        agents: list[KnowledgeAgent] = []
        for root in roots:
            p = Path(root)
            if not p.is_dir():
                continue
            agents.append(
                cls.okf(p, model=model, max_concepts=max_concepts, **backend_kwargs)
            )
        if not agents:
            raise ValueError(f"No valid OKF roots among: {roots!r}")
        return cls.multi(*agents)

    @classmethod
    def from_kb_root(
        cls,
        kb_root: str | Path,
        *,
        model: str = DEFAULT_MODEL,
        max_concepts: int = 3,
        include: list[str] | None = None,
        exclude: list[str] | None = None,
        **backend_kwargs: Any,
    ) -> MultiKnowledgeAgent:
        """Auto-discover OKF packs under *kb_root* (any domain subfolders).

        Scans immediate subdirectories that contain ``.md`` files. Optionally
        filter by directory name with *include* / *exclude*.

        Example layout (not email-specific)::

            kb/
              policies/
              pricing/
              faq/
              product_catalog/
        """
        root = Path(kb_root)
        if not root.is_dir():
            raise ValueError(f"kb_root not found or not a directory: {kb_root}")

        include_set = set(include) if include else None
        exclude_set = set(exclude or ())

        agents: list[KnowledgeAgent] = []
        for subdir in sorted(root.iterdir()):
            if not subdir.is_dir():
                continue
            name = subdir.name
            if name.startswith("."):
                continue
            if include_set is not None and name not in include_set:
                continue
            if name in exclude_set:
                continue
            if not any(subdir.rglob("*.md")):
                continue
            try:
                agents.append(
                    cls.okf(
                        subdir,
                        model=model,
                        max_concepts=max_concepts,
                        label=name,
                        **backend_kwargs,
                    )
                )
            except Exception:
                continue

        if not agents:
            raise ValueError(f"No valid OKF bundles found under {kb_root}")

        return cls.multi(*agents)


# ── Convenience cache for repeated step calls (any root path) ────────────


@lru_cache(maxsize=32)
def _cached_okf_agent(
    root: str,
    model: str,
    max_concepts: int,
) -> KnowledgeAgent:
    return KnowledgeAgentFactory.okf(root, model=model, max_concepts=max_concepts)


def okf_agent(
    root: str | Path,
    *,
    model: str = DEFAULT_MODEL,
    max_concepts: int = 5,
) -> KnowledgeAgent:
    """Cached OKF agent for *any* domain bundle path (preferred over hard-coded helpers)."""
    return _cached_okf_agent(str(Path(root)), model, max_concepts)


# Thin aliases kept for existing demo packages (delegate to generic factory).
def get_product_catalog_agent(model: str = DEFAULT_MODEL) -> KnowledgeAgent:
    """Alias: OKF agent for ``kb/product_catalog`` (domain example, not core API)."""
    return okf_agent("kb/product_catalog", model=model, max_concepts=5)


def get_faq_agent(model: str = DEFAULT_MODEL) -> KnowledgeAgent:
    """Alias: OKF agent for ``kb/faq`` (domain example, not core API)."""
    return okf_agent("kb/faq", model=model, max_concepts=3)
