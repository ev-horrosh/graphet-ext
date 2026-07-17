"""OKF knowledge backend tests (OKF v0.1)."""

from pathlib import Path

import pytest

from graphet_ext.knowledge.okf import OkfKnowledge

FIXTURE = Path(__file__).parent / "fixtures" / "okf_bundle"


@pytest.fixture
def kb() -> OkfKnowledge:
    return OkfKnowledge(FIXTURE)


@pytest.mark.asyncio
async def test_get_by_path_concept_id(kb: OkfKnowledge) -> None:
    # OKF concept id = path without .md
    chunk = await kb.get("pricing/pricing-rules")
    assert chunk is not None
    assert chunk.title == "Pricing rules"
    assert chunk.source == "okf"
    assert "95" in chunk.text
    assert "pricing" in chunk.meta.get("tags", [])
    assert chunk.meta.get("type") == "Playbook"


@pytest.mark.asyncio
async def test_retrieve_keyword(kb: OkfKnowledge) -> None:
    hits = await kb.retrieve("pricing", limit=5)
    assert hits
    assert hits[0].id == "pricing/pricing-rules"
    assert hits[0].score is not None and hits[0].score > 0


@pytest.mark.asyncio
async def test_retrieve_tag_filter(kb: OkfKnowledge) -> None:
    hits = await kb.retrieve("open", limit=5, filters={"tags": ["hours"]})
    assert len(hits) == 1
    assert hits[0].id == "hours/business-hours"
    assert "8am" in hits[0].text or "8" in hits[0].text


@pytest.mark.asyncio
async def test_retrieve_no_match(kb: OkfKnowledge) -> None:
    hits = await kb.retrieve("quantum entanglement", limit=5)
    assert hits == []


@pytest.mark.asyncio
async def test_missing_bundle(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        OkfKnowledge(tmp_path / "nope")


@pytest.mark.asyncio
async def test_index_md_not_a_concept(kb: OkfKnowledge) -> None:
    ids = kb.ids()
    assert "index" not in ids
    assert all("index" not in i for i in ids)
    assert await kb.get("index") is None


@pytest.mark.asyncio
async def test_progressive_map_prefers_index_md(kb: OkfKnowledge) -> None:
    text = await kb.progressive_map()
    assert "Pricing rules" in text
    assert "pricing/pricing-rules.md" in text
    # progressive map from index.md should not dump full labor rates body
    assert "$95" not in text


def test_conformance_fixture_ok(kb: OkfKnowledge) -> None:
    report = kb.check_conformance()
    assert report.ok
    assert report.concept_count == 2
