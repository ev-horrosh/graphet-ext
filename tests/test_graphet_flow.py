"""Optional integration: 2-step graphet flow with history + knowledge deps.

Skipped when graphet is not installed (core tests stay graphet-free).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

pytest.importorskip("graphet")

from graphet import LLMFlow, WorkflowEngine
from graphet.persistence import FilePersistence

from graphet_ext import (
    HistoryBackend,
    KnowledgeBackend,
    OkfKnowledge,
    SqliteHistoryStore,
    build_context,
)

FIXTURE = Path(__file__).parent / "fixtures" / "okf_bundle"


@dataclass
class EmailInput:
    from_email: str
    body: str


@dataclass
class EmailState:
    prompt_context: str = ""


@dataclass
class EmailResult:
    prompt_context: str


@dataclass
class AppDeps:
    db: HistoryBackend
    kb: KnowledgeBackend


def _build_flow() -> LLMFlow:
    flow = LLMFlow(
        name="ext_context_demo",
        state_type=EmailState,
        input_type=EmailInput,
        output_type=EmailResult,
        deps_type=AppDeps,
    )

    @flow.step()
    async def load_context(ctx):
        history = ctx.deps.db.format_for_prompt(ctx.inputs.from_email)
        chunks = await ctx.deps.kb.retrieve(ctx.inputs.body, limit=3)
        ctx.state.prompt_context = build_context(
            ticket=ctx.inputs.body,
            history_blurb=history,
            kb_chunks=chunks,
        )

    @flow.step()
    async def finish(ctx):
        return EmailResult(prompt_context=ctx.state.prompt_context)

    flow.chain("start", "load_context", "finish", "end")
    return flow


@pytest.mark.asyncio
async def test_graphet_flow_with_ext_deps(tmp_path: Path) -> None:
    db = SqliteHistoryStore(tmp_path / "app.db")
    db.migrate()
    cid = db.upsert_contact("a@b.com", name="Alex")
    db.insert_interaction(
        contact_id=cid,
        subject="Earlier price ask",
        intent="pricing",
        status="sent",
        final_reply="Quoted $95/hr.",
        external_id="prev-1",
    )

    kb = OkfKnowledge(FIXTURE)
    deps = AppDeps(db=db, kb=kb)
    flow = _build_flow()
    engine = WorkflowEngine(FilePersistence(tmp_path / "runs"))

    result = await engine.run(
        flow,
        input=EmailInput(
            from_email="a@b.com",
            body="Can you quote pricing for a service call?",
        ),
        deps=deps,
    )

    assert result is not None
    assert "Ticket" in result.prompt_context
    assert "Prior interactions" in result.prompt_context
    assert "pricing" in result.prompt_context.lower()

    run_dirs = list((tmp_path / "runs" / "ext_context_demo").glob("run_*"))
    assert len(run_dirs) == 1
    assert (run_dirs[0] / "events.jsonl").exists()
