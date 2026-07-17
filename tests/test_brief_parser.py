"""Tests for brief parser — structured analysis of freeform briefs."""
from __future__ import annotations

import json

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from graphet_ext.workflow.scaffold_pipeline import (
    BriefAnalysis,
    BriefParserAuthor,
    _parser_agent,
)

# ── Fake brief-parser function ─────────────────────────────────────────

FAKE_ANALYSIS = {
    "workflow_name": "email_triage",
    "description": "Triage incoming emails and draft replies",
    "pattern": "route",
    "agents": ["extract", "classify", "draft"],
    "agent_specs": [
        {
            "name": "extract",
            "system_prompt": "Extract structured data from the email",
            "output_type": "ExtractOut",
            "output_fields": {"intent": "str", "priority": "str"},
            "reads": ["text"],
            "writes": ["intent", "priority"],
        },
        {
            "name": "classify",
            "system_prompt": "Classify the email intent and priority",
            "output_type": "ClassifyOut",
            "output_fields": {"needs_kb": "str", "needs_calc": "str"},
            "reads": ["text", "intent"],
            "writes": ["needs_kb", "needs_calc"],
        },
        {
            "name": "draft",
            "system_prompt": "Draft a reply email",
            "output_type": "DraftOut",
            "output_fields": {"content": "str"},
            "reads": ["text", "intent", "priority"],
            "writes": ["draft"],
        },
    ],
    "state_fields": {
        "intent": "str",
        "priority": "str",
        "needs_kb": "str",
        "needs_calc": "str",
    },
    "input_model": "EmailInput",
    "output_model": "EmailResult",
    "edges": [
        {"from": "start", "to": "extract"},
        {"from": "extract", "to": "classify"},
        {"from": "classify", "to": "draft"},
        {"from": "draft", "to": "end"},
    ],
    "notes": "",
}


def _fake_brief_parser(messages, info: AgentInfo):
    return ModelResponse(parts=[TextPart(content=json.dumps(FAKE_ANALYSIS))])


# ── Tests ──────────────────────────────────────────────────────────────


def test_brief_analysis_model():
    a = BriefAnalysis(**FAKE_ANALYSIS)
    assert a.workflow_name == "email_triage"
    assert len(a.agents) == 3
    assert a.pattern == "route"
    assert a.state_fields["intent"] == "str"


def test_brief_parser_author_rejects_empty():
    author = BriefParserAuthor(model="fake")
    with pytest.raises(ValueError, match="empty"):
        author.parse("")


@pytest.mark.anyio
async def test_brief_parser_async():
    agent = _parser_agent(FunctionModel(_fake_brief_parser))
    result = await agent.run("Build an email triage agent that classifies and drafts replies")
    a = result.output
    assert isinstance(a, BriefAnalysis)
    assert a.workflow_name == "email_triage"
    assert len(a.agent_specs) == 3
    assert a.agent_specs[0].reads == ["text"]


@pytest.mark.anyio
async def test_brief_parser_author_parse_async():
    author = BriefParserAuthor(model=FunctionModel(_fake_brief_parser))
    a = await author.parse_async("Triage emails")
    assert a.workflow_name == "email_triage"
    assert a.pattern == "route"
