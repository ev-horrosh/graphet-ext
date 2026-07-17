"""Unit tests for build_context."""

from graphet_ext.context.pack import build_context
from graphet_ext.knowledge.types import KbChunk


def test_build_context_includes_sections() -> None:
    chunks = [
        KbChunk(
            id="pricing-rules",
            title="Pricing",
            text="Labor $95/hr",
            score=1.0,
            source="okf",
        )
    ]
    out = build_context(
        ticket="What do you charge?",
        history_blurb="Prior interactions:\n- none",
        kb_chunks=chunks,
    )
    assert "## Ticket" in out
    assert "What do you charge?" in out
    assert "## Prior interactions" in out
    assert "## Knowledge" in out
    assert "[pricing-rules]" in out
    assert "Labor $95/hr" in out


def test_build_context_truncates() -> None:
    chunks = [
        KbChunk(
            id="long",
            title="Long",
            text="x" * 500,
            score=None,
            source="okf",
        )
    ]
    out = build_context(
        ticket="t" * 200,
        history_blurb="h" * 200,
        kb_chunks=chunks,
        max_chars=100,
    )
    assert len(out) <= 100
    assert out.endswith("…[truncated]")


def test_build_context_empty_kb() -> None:
    out = build_context(
        ticket="hello",
        history_blurb="No prior interactions on file.",
        kb_chunks=[],
    )
    assert "No knowledge snippets matched." in out
