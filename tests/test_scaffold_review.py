"""Tests for scaffold_review — static analysis of generated scaffold output."""
from __future__ import annotations

import textwrap

from graphet_ext.workflow.scaffold_review import (
    ReviewResult,
    auto_fix,
    review_scaffold,
)


# ── Fixtures ───────────────────────────────────────────────────────────

GOOD_YAML = textwrap.dedent("""\
    name: test_flow
    version: 1
    state_model: TestState
    input_model: TestInput
    output_model: TestOutput
    nodes:
      extract:
        type: step
        function: extract
      classify:
        type: step
        function: classify
    edges:
    - from: start
      to: extract
    - from: extract
      to: classify
    - from: classify
      to: end
    scaffold:
      agents:
        extract:
          system_prompt: Extract structured data from the input.
          output_type: ExtractOut
          output_fields:
            intent: str
          reads:
            - text
          writes:
            - intent
        classify:
          system_prompt: Classify the input by intent.
          output_type: ClassifyOut
          output_fields:
            category: str
          reads:
            - text
            - intent
          writes:
            - intent
""")

GOOD_MODELS = textwrap.dedent("""\
    from __future__ import annotations
    from dataclasses import dataclass, field
    from graphet.register import register_model

    @register_model
    @dataclass
    class TestInput:
        text: str = ""

    @register_model
    @dataclass
    class TestState:
        note: str | None = None
        draft: str | None = None
        intent: str = ""

    @register_model
    @dataclass
    class TestOutput:
        result: str = ""
""")

GOOD_FUNCTIONS = textwrap.dedent("""\
    from __future__ import annotations
    from graphet.register import register
    from .ai_agents import _resolve_model, extract_agent, classify_agent

    @register
    async def extract(ctx) -> None:
        model = _resolve_model(getattr(ctx.deps, "model", None))
        text = getattr(ctx.inputs, "text", "")
        prompt = f"Extract from:\\n\\n{text}"
        result = await extract_agent(model).run(prompt)
        ctx.state.intent = getattr(result.output, 'intent', '')

    @register
    async def classify(ctx) -> None:
        model = _resolve_model(getattr(ctx.deps, "model", None))
        intent = ctx.state.intent
        prompt = f"Classify:\\nintent: {intent}"
        result = await classify_agent(model).run(prompt)
        ctx.state.intent = getattr(result.output, 'intent', '')
""")

GOOD_AGENTS = textwrap.dedent("""\
    from __future__ import annotations
    import os
    from functools import lru_cache
    from pydantic import BaseModel, Field
    from pydantic_ai import Agent

    def _resolve_model(explicit):
        return explicit or os.environ.get('GRAPHET_YAML_MODEL', 'openai:gpt-5.4-nano')

    class ExtractOut(BaseModel):
        intent: str = Field(default="")

    class ClassifyOut(BaseModel):
        intent: str = Field(default="")

    @lru_cache(maxsize=8)
    def extract_agent(model):
        return Agent(model, output_type=ExtractOut, system_prompt="extract")

    @lru_cache(maxsize=8)
    def classify_agent(model):
        return Agent(model, output_type=ClassifyOut, system_prompt="classify")
""")


# ── Tests ──────────────────────────────────────────────────────────────


def test_clean_scaffold_passes():
    r = review_scaffold(GOOD_YAML, GOOD_FUNCTIONS, GOOD_MODELS, GOOD_AGENTS)
    assert r.ok
    assert not r.errors


def test_duplicate_edge_warning():
    yaml_with_dupe = GOOD_YAML.replace(
        "- from: start\n  to: extract\n- from: extract",
        "- from: start\n  to: extract\n- from: start\n  to: extract\n- from: extract",
    )
    r = review_scaffold(yaml_with_dupe, GOOD_FUNCTIONS, GOOD_MODELS, GOOD_AGENTS)
    assert r.ok  # warning, not error
    assert any("Duplicate edge" in i.message for i in r.issues)


def test_missing_function_error():
    bad_fn = GOOD_FUNCTIONS.replace("async def extract", "async def parse")
    r = review_scaffold(GOOD_YAML, bad_fn, GOOD_MODELS, GOOD_AGENTS)
    assert not r.ok
    assert any("Missing function definition: extract" in i.message for i in r.errors)


def test_syntax_error_detected():
    bad_py = "def broken(\n"
    r = review_scaffold(GOOD_YAML, bad_py, GOOD_MODELS, GOOD_AGENTS)
    assert not r.ok
    assert any("Syntax error" in i.message for i in r.errors)


def test_undeclared_state_field_write():
    bad_fn = GOOD_FUNCTIONS.replace(
        "ctx.state.intent =",
        "ctx.state.unknown_field =",
    )
    r = review_scaffold(GOOD_YAML, bad_fn, GOOD_MODELS, GOOD_AGENTS)
    assert not r.ok
    assert any("undeclared state field: unknown_field" in i.message for i in r.errors)


def test_resolve_model_missing():
    bad_agents = GOOD_AGENTS.replace("def _resolve_model", "def _get_model")
    r = review_scaffold(GOOD_YAML, GOOD_FUNCTIONS, GOOD_MODELS, bad_agents)
    assert not r.ok
    assert any("_resolve_model" in i.message for i in r.errors)


def test_prompt_literal_braces_detected():
    bad_fn = GOOD_FUNCTIONS.replace(
        'prompt = f"Extract from:\\n\\n{text}"',
        'prompt = "Extract from:\\n\\n{text}"',
    )
    r = review_scaffold(GOOD_YAML, bad_fn, GOOD_MODELS, GOOD_AGENTS)
    assert not r.ok
    assert any("literal {text}" in i.message for i in r.errors)


def test_route_selector_field_missing():
    yaml_with_route = textwrap.dedent("""\
        name: test_flow
        version: 1
        state_model: TestState
        input_model: TestInput
        output_model: TestOutput
        nodes:
          extract:
            type: step
            function: extract
          route_intent:
            type: route
            selector: state.missing_field
            routes:
              'yes': extract
              'no': extract
            fallback: extract
        edges:
        - from: start
          to: extract
        - from: extract
          to: route_intent
        - from: route_intent
          to: extract
    """)
    r = review_scaffold(yaml_with_route, GOOD_FUNCTIONS, GOOD_MODELS, GOOD_AGENTS)
    assert any("missing_field" in i.message for i in r.issues)


def test_auto_fix_duplicate_edges():
    yaml_with_dupe = textwrap.dedent("""\
        name: test
        version: 1
        state_model: S
        nodes:
          a:
            type: step
            function: a
        edges:
        - from: start
          to: a
        - from: start
          to: a
        - from: a
          to: end
    """)
    fixed, _, _, _, fixes = auto_fix(yaml_with_dupe, GOOD_FUNCTIONS, GOOD_MODELS, GOOD_AGENTS)
    assert any("duplicate edge" in f.lower() for f in fixes)
    # Verify no more duplicate
    import yaml
    data = yaml.safe_load(fixed)
    seen = set()
    for e in data["edges"]:
        key = (e["from"], e["to"])
        assert key not in seen
        seen.add(key)


def test_auto_fix_prompt_fstring():
    bad_fn = 'prompt = "Input: {text}"\n'
    _, fixed, _, _, fixes = auto_fix(GOOD_YAML, bad_fn, GOOD_MODELS, GOOD_AGENTS)
    assert any("f-prefix" in f for f in fixes)
    assert 'prompt = f"Input: {text}"' in fixed


def test_review_and_fix_loop(tmp_path):
    """Integration: scaffold_from_yaml runs review + fix automatically."""
    from graphet_ext.workflow.codegen import scaffold_from_yaml

    sf = scaffold_from_yaml(GOOD_YAML)
    issues = []
    from graphet_ext.workflow.scaffold_review import review_scaffold

    r = review_scaffold(sf.workflow_yaml, sf.functions_py, sf.models_py, sf.ai_agents_py)
    # Should be clean (auto-fixes applied during generation)
    assert r.ok, f"Remaining issues: {[i.message for i in r.errors]}"
