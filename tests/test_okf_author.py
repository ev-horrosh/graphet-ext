"""OKF writer + plan parsing (no live LLM)."""

from pathlib import Path

import pytest

from graphet_ext.knowledge.author import (
    DocAction,
    OkfBundleWriter,
    OkfDocProposal,
    OkfIngestPlan,
    author_and_apply,
)
from graphet_ext.knowledge.okf import OkfKnowledge, parse_frontmatter, render_okf_markdown
from graphet_ext.knowledge.pydantic_ai_author import plan_from_output


class _FakeAuthor:
    """Test double — KnowledgeAuthor without network."""

    def __init__(self, plan: OkfIngestPlan) -> None:
        self._plan = plan

    async def propose(self, text, *, existing=None, default_folder="inbox", mode="bootstrap"):
        return self._plan


def test_render_okf_v01_fields() -> None:
    md = render_okf_markdown(
        type="Playbook",
        title="Pricing rules",
        description="Labor rates",
        body="Labor $95/hr",
        tags=["pricing"],
    )
    meta, body = parse_frontmatter(md)
    assert meta["type"] == "Playbook"
    assert "id" not in meta
    assert "95" in body


def test_writer_create_upsert_merge(tmp_path: Path) -> None:
    writer = OkfBundleWriter(tmp_path)
    plan = OkfIngestPlan(
        docs=[
            OkfDocProposal(
                id="hours/business-hours",
                title="Hours",
                body="Mon-Fri 8-5",
                path="hours/business-hours.md",
                type="Reference",
                tags=["hours"],
                action=DocAction.CREATE,
            )
        ]
    )
    assert writer.apply(plan).written == ["hours/business-hours.md"]
    plan2 = OkfIngestPlan(
        docs=[
            OkfDocProposal(
                id="hours/business-hours",
                title="Hours",
                body="Saturday by appointment",
                path="hours/business-hours.md",
                type="Reference",
                action=DocAction.MERGE,
            )
        ]
    )
    assert writer.apply(plan2).updated == ["hours/business-hours.md"]
    text = (tmp_path / "hours/business-hours.md").read_text(encoding="utf-8")
    assert "Mon-Fri" in text and "Saturday" in text


@pytest.mark.asyncio
async def test_author_and_apply_with_fake(tmp_path: Path) -> None:
    plan = OkfIngestPlan(
        docs=[
            OkfDocProposal(
                id="pricing/rates",
                title="Rates",
                body="Labor $95/hr",
                path="pricing/rates.md",
                type="Playbook",
                description="Labor rates",
                tags=["pricing"],
            )
        ],
        model="fake",
    )
    out, applied = await author_and_apply(
        _FakeAuthor(plan), "pricing notes", tmp_path / "kb", mode="bootstrap"
    )
    assert out.docs
    assert applied.written
    kb = OkfKnowledge(tmp_path / "kb")
    assert await kb.get("pricing/rates") is not None
    hits = await kb.retrieve("pricing labor", limit=2)
    assert hits


def test_plan_from_output() -> None:
    from graphet_ext.knowledge.pydantic_ai_author import PlanOut, DocOut

    out = PlanOut(
        source_summary="s",
        docs=[
            DocOut(
                id="hours/business-hours",
                type="Reference",
                title="Hours",
                path="hours/business-hours.md",
                tags=["hours"],
                action="upsert",
                body="Open 8-5",
            )
        ],
    )
    plan = plan_from_output(out, model="openai:gpt-5.4-nano")
    assert plan.docs[0].id == "hours/business-hours"
    assert plan.model == "openai:gpt-5.4-nano"
