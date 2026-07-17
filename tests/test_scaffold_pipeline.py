"""Tests for scaffold pipeline — LLMFlow-based brief → code pipeline.

All LLM calls mocked via pydantic-ai FunctionModel.
"""
from __future__ import annotations

import json
from dataclasses import asdict

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from graphet_ext.workflow.scaffold_pipeline import BriefAnalysis, AgentSpec
from graphet_ext.workflow.scaffold_pipeline import (
    ScaffoldPipeline,
    ScaffoldPipelineResult,
    ScaffoldState,
    build_scaffold_flow,
    _parse_brief_step,
    _review_code_step,
)
from graphet_ext.workflow.codegen import ScaffoldFiles


# ── Fake agent outputs ─────────────────────────────────────────────────

FAKE_ANALYSIS = BriefAnalysis(
    workflow_name="email_triage",
    description="Triage incoming emails and draft replies",
    pattern="route",
    agents=["extract", "classify", "draft"],
    agent_specs=[
        AgentSpec(
            name="extract",
            system_prompt="Extract structured data from the email",
            output_type="ExtractOut",
            output_fields={"intent": "str", "priority": "str"},
            reads=["text"],
            writes=["intent", "priority"],
        ),
        AgentSpec(
            name="classify",
            system_prompt="Classify the email intent",
            output_type="ClassifyOut",
            output_fields={"needs_kb": "str", "needs_calc": "str"},
            reads=["text", "intent"],
            writes=["needs_kb", "needs_calc"],
        ),
        AgentSpec(
            name="draft",
            system_prompt="Draft a reply email",
            output_type="DraftOut",
            output_fields={"content": "str"},
            reads=["text", "intent", "priority"],
            writes=["draft"],
        ),
    ],
    state_fields={"intent": "str", "priority": "str", "needs_kb": "str", "needs_calc": "str"},
    input_model="EmailInput",
    output_model="EmailResult",
    edges=[
        {"from": "start", "to": "extract"},
        {"from": "extract", "to": "classify"},
        {"from": "classify", "to": "draft"},
        {"from": "draft", "to": "end"},
    ],
)

FAKE_REVIEW_OK = {"issues": [], "ok": True}
FAKE_REVIEW_FIX = {"issues": ["prompt is too vague"], "ok": False}

FAKE_YAML = """\
name: email_triage
version: 1
state_model: EmailState
input_model: EmailInput
output_model: EmailResult
nodes:
  extract:
    type: step
    function: extract
  classify:
    type: step
    function: classify
  draft:
    type: step
    function: draft
edges:
- from: start
  to: extract
- from: extract
  to: classify
- from: classify
  to: draft
- from: draft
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
      system_prompt: Classify the email by intent.
      output_type: ClassifyOut
      output_fields:
        category: str
      reads:
        - text
        - intent
      writes:
        - intent
    draft:
      system_prompt: Draft a reply email.
      output_type: DraftOut
      output_fields:
        content: str
      reads:
        - text
        - intent
      writes:
        - draft
"""


# ── Fake function factories ────────────────────────────────────────────


def _make_fake_analysis(messages, info: AgentInfo):
    return ModelResponse(parts=[TextPart(content=json.dumps(asdict(FAKE_ANALYSIS)))])


def _make_fake_review(messages, info: AgentInfo):
    return ModelResponse(parts=[TextPart(content=json.dumps(FAKE_REVIEW_OK))])


# ── State tests ────────────────────────────────────────────────────────


def test_scaffold_state_defaults():
    s = ScaffoldState()
    assert s.brief == ""
    assert s.generation_count == 0
    assert s.review_action == "accept"
    assert s.analysis is None


def test_scaffold_pipeline_result():
    sf = ScaffoldFiles(
        workflow_yaml="name: test\n",
        models_py="class T: pass\n",
        functions_py="def t(): pass\n",
        run_py="print('hi')\n",
    )
    r = ScaffoldPipelineResult(scaffold=sf, valid=True)
    assert r.valid
    assert r.errors == []


# ── Flow definition tests ─────────────────────────────────────────────


def test_pipeline_flow_has_correct_nodes():
    flow = build_scaffold_flow()
    names = set(flow.nodes.keys())
    assert "parse_brief" in names
    assert "design_workflow" in names
    assert "generate_code" in names
    assert "review_code" in names


def test_pipeline_flow_has_revision_loop():
    flow = build_scaffold_flow()
    edge_pairs = {(e.source, e.destination) for e in flow.edges}
    assert ("review_code", "review_route") in edge_pairs
    assert ("start", "parse_brief") in edge_pairs
    assert ("parse_brief", "design_workflow") in edge_pairs
    assert ("design_workflow", "generate_code") in edge_pairs
    assert ("generate_code", "review_code") in edge_pairs


# ── Step function tests with FunctionModel ────────────────────────────


@pytest.mark.anyio
async def test_parse_brief_step():
    state = ScaffoldState(brief="Build an email triage agent")
    ctx = type("Ctx", (), {"state": state, "deps": type("D", (), {"model": FunctionModel(_make_fake_analysis)})()})()
    await _parse_brief_step(ctx)
    assert state.analysis is not None
    assert state.analysis.workflow_name == "email_triage"
    assert len(state.analysis.agents) == 3


@pytest.mark.anyio
async def test_review_code_step_clean():
    state = ScaffoldState(
        functions_py="@register\nasync def extract(ctx): pass\n",
        models_py="class AppState:\n    note: str | None = None\n",
        generation_count=1,
    )
    ctx = type("Ctx", (), {"state": state, "deps": type("D", (), {"model": FunctionModel(_make_fake_review)})()})()
    await _review_code_step(ctx)
    assert state.review_ok is True
    assert state.review_action == "accept"


# ── Deterministic mode tests ──────────────────────────────────────────


def test_deterministic_mode_with_valid_yaml():
    pipeline = ScaffoldPipeline(deterministic=True)
    result = pipeline.run(FAKE_YAML)
    assert result.valid
    assert "extract" in result.scaffold.functions_py
    assert "classify" in result.scaffold.functions_py
    assert "draft" in result.scaffold.functions_py


def test_deterministic_mode_with_invalid_yaml():
    pipeline = ScaffoldPipeline(deterministic=True)
    result = pipeline.run("not yaml at all {{{")
    assert not result.valid
    assert len(result.errors) > 0


# ── Pipeline graph structure test ─────────────────────────────────────


def test_pipeline_route_configured():
    flow = build_scaffold_flow()
    route_node = flow.nodes.get("review_route")
    assert route_node is not None
    assert getattr(route_node, "type", "") == "route"
    meta = getattr(route_node, "metadata", {})
    assert meta.get("selector") == "state.review_action"
    routes = meta.get("routes", {})
    assert "revise" in routes
    assert "accept" in routes
