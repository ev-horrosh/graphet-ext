"""Domain-neutral KnowledgeAgentFactory (no live LLM for factory construction)."""

from __future__ import annotations

from pathlib import Path

import pytest

from graphet_ext.knowledge.agent import (
    KnowledgeAgentFactory,
    KnowledgeEnrichment,
    MultiKnowledgeAgent,
    okf_agent,
)
from graphet_ext.knowledge.okf import render_okf_markdown
from graphet_ext.workflow.yaml_creator import classify_fn


def _write_okf(dir: Path, name: str, body: str = "facts") -> None:
    dir.mkdir(parents=True, exist_ok=True)
    (dir / f"{name}.md").write_text(
        render_okf_markdown(
            type="Note",
            body=body,
            title=name.replace("-", " ").title(),
            tags=["test"],
        ),
        encoding="utf-8",
    )


def test_classify_fn_knowledge_vs_skip() -> None:
    assert classify_fn("load_kb") == "knowledge"
    assert classify_fn("knowledge_enricher") == "knowledge"
    assert classify_fn("fetch_kb") == "knowledge"
    assert classify_fn("skip_kb") == "noop"
    assert classify_fn("extract") == "agent"
    assert classify_fn("critique") == "bool"
    assert classify_fn("finish") == "finish"


def test_factory_okf_and_from_roots(tmp_path: Path) -> None:
    pack_a = tmp_path / "policies"
    pack_b = tmp_path / "pricing"
    _write_okf(pack_a, "overtime")
    _write_okf(pack_b, "labor-rates")

    a = KnowledgeAgentFactory.okf(pack_a, model="openai:gpt-5.4-nano")
    assert a.label == "policies"

    multi = KnowledgeAgentFactory.from_roots(
        [pack_a, pack_b], model="openai:gpt-5.4-nano"
    )
    assert isinstance(multi, MultiKnowledgeAgent)
    assert len(multi.agents) == 2


def test_factory_from_kb_root_include_exclude(tmp_path: Path) -> None:
    for name in ("faq", "policies", "scratch"):
        _write_okf(tmp_path / name, "doc")

    multi = KnowledgeAgentFactory.from_kb_root(
        tmp_path,
        model="openai:gpt-5.4-nano",
        include=["faq", "policies"],
        exclude=["scratch"],
    )
    labels = {a.label for a in multi.agents}
    assert labels == {"faq", "policies"}


def test_factory_from_kb_root_missing() -> None:
    with pytest.raises(ValueError, match="not found"):
        KnowledgeAgentFactory.from_kb_root("/no/such/kb/root/ever")


def test_okf_agent_cache(tmp_path: Path) -> None:
    pack = tmp_path / "locations"
    _write_okf(pack, "hq")
    a1 = okf_agent(pack, model="openai:gpt-5.4-nano", max_concepts=2)
    a2 = okf_agent(pack, model="openai:gpt-5.4-nano", max_concepts=2)
    assert a1 is a2


def test_enrichment_model_has_sources() -> None:
    e = KnowledgeEnrichment(
        knowledge_snippets="x",
        sources=["policies"],
        chosen_concept_ids=["a"],
    )
    assert e.sources == ["policies"]


def test_codegen_knowledge_step_uses_factory() -> None:
    from graphet_ext.workflow.codegen import scaffold_from_yaml

    yaml_text = """
name: ticket_kb
version: 1
state_model: TicketState
input_model: TicketInput
output_model: TicketResult
nodes:
  extract:
    type: step
    function: extract
  load_kb:
    type: step
    function: load_kb
  finish:
    type: step
    function: finish
edges:
  - from: start
    to: extract
  - from: extract
    to: load_kb
  - from: load_kb
    to: finish
  - from: finish
    to: end
scaffold:
  state_fields:
    intent: str
    kb_context: str
  agents:
    extract:
      system_prompt: Extract intent from the ticket.
      output_type: ExtractOut
      output_fields:
        intent: str
      reads: [text]
      writes: [intent]
"""
    sc = scaffold_from_yaml(yaml_text)
    assert "KnowledgeAgentFactory" in sc.functions_py
    assert "from_kb_root" in sc.functions_py
    assert "async def load_kb" in sc.functions_py
    # knowledge steps are not LLM agent factories
    assert "load_kb_agent" not in (sc.ai_agents_py or "")
    assert "extract_agent" in (sc.ai_agents_py or "")
