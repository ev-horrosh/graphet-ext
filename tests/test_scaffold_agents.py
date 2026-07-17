"""ScaffoldAgentAuthor helpers (no live LLM)."""

from graphet_ext.workflow.codegen import (
    ScaffoldAgentAuthor,
    _SCAFFOLD_KNOWLEDGE,
    _strip_fences,
    validate_scaffold_modules,
    ScaffoldFiles,
    write_scaffold,
)

SAMPLE_YAML = """
name: triage
version: 1
state_model: TriageState
input_model: TriageInput
output_model: TriageResult
nodes:
  extract:
    type: step
    function: extract
    timeout: 60.0
  finish:
    type: step
    function: finish
edges:
  - from: start
    to: extract
  - from: extract
    to: finish
  - from: finish
    to: end
"""

GOOD_MODELS = """
from __future__ import annotations
from dataclasses import dataclass
from pydantic import BaseModel
from graphet.register import register_model

@register_model
@dataclass
class TriageInput:
    text: str = ""

@register_model
@dataclass
class TriageState:
    note: str | None = None
    draft: str | None = None

@register_model
@dataclass
class TriageResult:
    result: str = ""

class ExtractOut(BaseModel):
    summary: str
"""

GOOD_AGENTS = '''
from functools import lru_cache
from pydantic_ai import Agent
from .models import ExtractOut

EXTRACT_INSTRUCTIONS = """Extract key facts from the input text."""

@lru_cache(maxsize=8)
def extract_agent(model: str) -> Agent[None, ExtractOut]:
    return Agent(model, output_type=ExtractOut, system_prompt=EXTRACT_INSTRUCTIONS)
'''

GOOD_FUNCS = """
from __future__ import annotations
import os
from graphet.register import register
from .ai_agents import extract_agent
from .models import TriageResult

@register
async def extract(ctx) -> None:
    model = getattr(ctx.deps, "model", None) or os.environ.get(
        "GRAPHET_YAML_MODEL", "openai:gpt-5.4-nano"
    )
    prompt = f"text: {getattr(ctx.inputs, 'text', '')}"
    result = await extract_agent(model).run(prompt)
    ctx.state.note = result.output.summary

@register
async def finish(ctx) -> TriageResult:
    return TriageResult(result=ctx.state.note or "ok")
"""


def test_scaffold_knowledge_is_standalone() -> None:
    k = _SCAFFOLD_KNOWLEDGE
    assert "playground" not in k.lower()
    assert "examples/" not in k
    assert "Agent" in k
    assert "system prompt" in k.lower() or "system_prompt" in k
    assert "all needed context" in k.lower() or "pass everything" in k.lower()


def test_strip_fences() -> None:
    raw = "```python\nprint(1)\n```"
    assert _strip_fences(raw).strip() == "print(1)"


def test_validate_scaffold_modules_ok() -> None:
    errs = validate_scaffold_modules(
        models_py=GOOD_MODELS,
        ai_agents_py=GOOD_AGENTS,
        functions_py=GOOD_FUNCS,
        yaml_text=SAMPLE_YAML,
    )
    assert errs == []


def test_validate_scaffold_modules_missing_fn() -> None:
    errs = validate_scaffold_modules(
        models_py=GOOD_MODELS,
        ai_agents_py=GOOD_AGENTS,
        functions_py="@register\nasync def finish(ctx):\n    pass\n",
        yaml_text=SAMPLE_YAML,
    )
    assert any("extract" in e for e in errs)


def test_write_includes_ai_agents(tmp_path) -> None:
    sc = ScaffoldFiles(
        workflow_yaml=SAMPLE_YAML,
        models_py=GOOD_MODELS,
        functions_py=GOOD_FUNCS,
        run_py="# run\n",
        workflow_name="triage",
        ai_agents_py=GOOD_AGENTS,
    )
    paths = write_scaffold(sc, tmp_path / "pkg", overwrite=True)
    names = {p.name for p in paths}
    assert "ai_agents.py" in names
    assert (tmp_path / "pkg" / "ai_agents.py").read_text().find("EXTRACT_INSTRUCTIONS") >= 0


def test_author_rejects_invalid_yaml_to_plain() -> None:
    import asyncio

    result = asyncio.run(ScaffoldAgentAuthor().generate("not yaml at all {{{"))
    assert result.valid is False
    assert result.errors
    assert result.scaffold.functions_py  # plain stub still produced
    assert result.scaffold.ai_agents_py is None
