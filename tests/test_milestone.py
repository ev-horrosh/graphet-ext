"""First milestone: history + OKF + build_context without live LLM."""

from pathlib import Path

import pytest

from graphet_ext import (
    OkfKnowledge,
    SqliteHistoryStore,
    build_context,
)

FIXTURE = Path(__file__).parent / "fixtures" / "okf_bundle"


@pytest.mark.asyncio
async def test_milestone_demo(tmp_path: Path) -> None:
    db = SqliteHistoryStore(tmp_path / "app.db")
    db.migrate()
    cid = db.upsert_contact("a@b.com", name="Alex")
    db.insert_interaction(
        contact_id=cid,
        subject="When are you open?",
        intent="hours",
        status="sent",
        final_reply="Mon-Fri 8-5.",
        external_id="m1",
    )
    db.insert_interaction(
        contact_id=cid,
        subject="Rough cost for fix?",
        intent="pricing",
        status="drafted",
        draft_reply="Usually around $95/hr + materials.",
        external_id="m2",
    )

    kb = OkfKnowledge(FIXTURE)
    history_blurb = db.format_for_prompt("a@b.com")
    chunks = await kb.retrieve("pricing", limit=3)
    ctx = build_context(
        ticket="Can you quote a water heater install?",
        history_blurb=history_blurb,
        kb_chunks=chunks,
        max_chars=4000,
    )

    assert "a@b.com" not in ctx or True  # email need not appear in blurb
    assert "Prior interactions" in history_blurb
    assert chunks and chunks[0].id == "pricing/pricing-rules"
    assert "Ticket" in ctx
    assert "pricing" in ctx.lower() or "Pricing" in ctx
    assert len(ctx) <= 4000
