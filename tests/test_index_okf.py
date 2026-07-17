"""OKF → SQLite FTS indexer."""

from __future__ import annotations

from pathlib import Path

import pytest

from graphet_ext.knowledge.backends import SqliteKnowledgeBackend
from graphet_ext.knowledge.index_okf import index_kb_root_to_sqlite, index_okf_to_sqlite
from graphet_ext.knowledge.okf import render_okf_markdown


def _okf_doc(dir: Path, rel: str, title: str, body: str, tags: list[str] | None = None) -> None:
    path = dir / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        render_okf_markdown(
            type="Reference",
            body=body,
            title=title,
            tags=tags or ["test"],
        ),
        encoding="utf-8",
    )


def test_index_okf_to_sqlite(tmp_path: Path) -> None:
    pack = tmp_path / "pricing"
    _okf_doc(pack, "labor-rates.md", "Labor Rates", "Weekend rate is $150/hr for overtime.")
    _okf_doc(pack, "materials.md", "Materials", "Copper pipe SKU-C12 costs $4 per foot.")

    db = tmp_path / "kb.sqlite"
    result = index_okf_to_sqlite(pack, db)
    assert result.upserted >= 2
    assert not result.errors

    backend = SqliteKnowledgeBackend(db)
    try:
        import asyncio

        chunks = asyncio.run(backend.retrieve("weekend overtime", limit=3))
        assert len(chunks) >= 1
        texts = " ".join(c.text for c in chunks)
        assert "150" in texts or "Weekend" in texts or "overtime" in texts.lower()
    finally:
        backend.close()


def test_index_kb_root(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    _okf_doc(kb / "faq", "hours.md", "Hours", "Open Mon-Fri 8-5.")
    _okf_doc(kb / "pricing", "rates.md", "Rates", "Standard job is $95/hr.")

    db = tmp_path / "all.sqlite"
    result = index_kb_root_to_sqlite(kb, db)
    assert result.upserted >= 2
    assert any(i.startswith("faq/") for i in result.concept_ids)
    assert any(i.startswith("pricing/") for i in result.concept_ids)


@pytest.mark.asyncio
async def test_hybrid_retrieve(tmp_path: Path) -> None:
    from graphet_ext.knowledge.backends import OkfKnowledgeBackend
    from graphet_ext.knowledge.hybrid import HybridKnowledge

    pack = tmp_path / "policies"
    _okf_doc(pack, "safety.md", "Safety", "Hard hats required on all job sites.")

    db = tmp_path / "idx.sqlite"
    index_okf_to_sqlite(pack, db)

    hybrid = HybridKnowledge(
        [
            OkfKnowledgeBackend(pack),
            SqliteKnowledgeBackend(db),
        ]
    )
    chunks = await hybrid.retrieve("hard hats", limit=3)
    assert len(chunks) >= 1
    assert any("hat" in c.text.lower() or "Hard" in c.text for c in chunks)
