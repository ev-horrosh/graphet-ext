"""Index-first knowledge map: LLM should not need every body."""

from pathlib import Path

import pytest

from graphet_ext.context.pack import build_context
from graphet_ext.knowledge.map import format_index_for_prompt, resolve_selection
from graphet_ext.knowledge.okf import OkfKnowledge, render_okf_markdown
from graphet_ext.knowledge.types import KbIndexEntry


def _seed(root: Path) -> None:
    (root / "pricing").mkdir(parents=True)
    (root / "hours").mkdir(parents=True)
    (root / "pricing" / "pricing-rules.md").write_text(
        render_okf_markdown(
            type="Playbook",
            title="Pricing rules",
            description="Labor and materials rates",
            body="SECRET_FULL_PRICING_BODY labor is 95 per hour " + ("x" * 200),
            tags=["pricing"],
        ),
        encoding="utf-8",
    )
    (root / "hours" / "business-hours.md").write_text(
        render_okf_markdown(
            type="Reference",
            title="Business hours",
            description="Shop open hours",
            body="SECRET_FULL_HOURS_BODY open mon-fri",
            tags=["hours"],
        ),
        encoding="utf-8",
    )


@pytest.mark.asyncio
async def test_index_has_no_full_bodies(tmp_path: Path) -> None:
    _seed(tmp_path)
    kb = OkfKnowledge(tmp_path)
    entries = await kb.index()
    assert len(entries) == 2
    for e in entries:
        assert isinstance(e, KbIndexEntry)
        assert e.path
        assert "SECRET_FULL" not in (e.summary or "")

    map_text = format_index_for_prompt(entries)
    assert "pricing/pricing-rules" in map_text
    assert "pricing/pricing-rules.md" in map_text
    assert "SECRET_FULL_PRICING_BODY" not in map_text
    assert "SECRET_FULL_HOURS_BODY" not in map_text


@pytest.mark.asyncio
async def test_get_many_only_selected(tmp_path: Path) -> None:
    _seed(tmp_path)
    kb = OkfKnowledge(tmp_path, cache_bodies=False)
    chunks = await resolve_selection(kb, ids=["pricing/pricing-rules"], max_docs=5)
    assert len(chunks) == 1
    assert "SECRET_FULL_PRICING_BODY" in chunks[0].text
    hours = await kb.get("hours/business-hours")
    assert hours is not None
    assert "SECRET_FULL_HOURS_BODY" in hours.text


@pytest.mark.asyncio
async def test_retrieve_loads_only_top_n_bodies(tmp_path: Path) -> None:
    _seed(tmp_path)
    kb = OkfKnowledge(tmp_path)
    hits = await kb.retrieve("pricing labor", limit=1)
    assert len(hits) == 1
    assert hits[0].id == "pricing/pricing-rules"
    assert "SECRET_FULL_PRICING_BODY" in hits[0].text


@pytest.mark.asyncio
async def test_build_context_can_include_map_without_dumping_all(tmp_path: Path) -> None:
    _seed(tmp_path)
    kb = OkfKnowledge(tmp_path)
    idx = await kb.index()
    selected = await kb.get_many(["pricing/pricing-rules"])
    ctx = build_context(
        ticket="quote please",
        history_blurb="none",
        kb_chunks=selected,
        kb_index=idx,
        max_chars=8000,
    )
    assert "Knowledge map" in ctx
    assert "pricing/pricing-rules" in ctx
    assert "SECRET_FULL_PRICING_BODY" in ctx
    assert "SECRET_FULL_HOURS_BODY" not in ctx


@pytest.mark.asyncio
async def test_index_path_prefix_filter(tmp_path: Path) -> None:
    _seed(tmp_path)
    kb = OkfKnowledge(tmp_path)
    only_pricing = await kb.index(filters={"path_prefix": "pricing/"})
    assert len(only_pricing) == 1
    assert only_pricing[0].id == "pricing/pricing-rules"


@pytest.mark.asyncio
async def test_write_and_read_index_md(tmp_path: Path) -> None:
    _seed(tmp_path)
    kb = OkfKnowledge(tmp_path)
    path = kb.write_index_md()
    assert path.name == "index.md"
    text = path.read_text(encoding="utf-8")
    assert "okf_version" in text
    assert "Pricing rules" in text
    # re-load: index.md is not a concept
    kb2 = OkfKnowledge(tmp_path)
    assert kb2.check_conformance().ok
    assert len(kb2.ids()) == 2
