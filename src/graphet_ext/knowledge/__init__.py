"""Knowledge retrieval + OKF authoring + domain-neutral agents."""

from graphet_ext.knowledge.author import (
    ApplyResult,
    DocAction,
    KnowledgeAuthor,
    OkfBundleWriter,
    OkfDocProposal,
    OkfIngestPlan,
    author_and_apply,
)
from graphet_ext.knowledge.backends import OkfKnowledgeBackend, SqliteKnowledgeBackend
from graphet_ext.knowledge.hybrid import HybridKnowledge
from graphet_ext.knowledge.index_okf import (
    IndexResult,
    index_kb_root_to_sqlite,
    index_okf_to_sqlite,
)
from graphet_ext.knowledge.map import format_index_for_prompt, resolve_selection
from graphet_ext.knowledge.okf import (
    OKF_VERSION,
    OkfKnowledge,
    concept_id_from_path,
    render_okf_markdown,
)
from graphet_ext.knowledge.types import KbChunk, KbIndexEntry, KnowledgeBackend

# Optional: pydantic-ai KnowledgeAgent (needs ``uv sync --extra ai``)
try:
    from graphet_ext.knowledge.agent import (
        KnowledgeAgent,
        KnowledgeAgentFactory,
        KnowledgeEnrichment,
        MultiKnowledgeAgent,
        okf_agent,
    )
except ImportError:  # pragma: no cover
    KnowledgeAgent = None  # type: ignore[misc, assignment]
    KnowledgeAgentFactory = None  # type: ignore[misc, assignment]
    KnowledgeEnrichment = None  # type: ignore[misc, assignment]
    MultiKnowledgeAgent = None  # type: ignore[misc, assignment]
    okf_agent = None  # type: ignore[misc, assignment]

__all__ = [
    "OKF_VERSION",
    "ApplyResult",
    "DocAction",
    "HybridKnowledge",
    "IndexResult",
    "KbChunk",
    "KbIndexEntry",
    "KnowledgeAuthor",
    "KnowledgeBackend",
    "KnowledgeAgent",
    "KnowledgeAgentFactory",
    "KnowledgeEnrichment",
    "MultiKnowledgeAgent",
    "OkfBundleWriter",
    "OkfDocProposal",
    "OkfIngestPlan",
    "OkfKnowledge",
    "OkfKnowledgeBackend",
    "SqliteKnowledgeBackend",
    "author_and_apply",
    "concept_id_from_path",
    "format_index_for_prompt",
    "index_kb_root_to_sqlite",
    "index_okf_to_sqlite",
    "okf_agent",
    "render_okf_markdown",
    "resolve_selection",
]
