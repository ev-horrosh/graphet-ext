"""Inbound dispatch tests."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from graphet_ext.history.sqlite import SqliteHistoryStore
from graphet_ext.inbound import InboundMessage, dispatch_inbound


@pytest.fixture
def store(tmp_path: Path) -> SqliteHistoryStore:
    s = SqliteHistoryStore(tmp_path / "h.db")
    s.migrate()
    return s


@pytest.mark.asyncio
async def test_dispatch_create_only(store: SqliteHistoryStore) -> None:
    msg = InboundMessage(
        external_id="msg-1",
        from_email="A@B.com",
        subject="Hi",
        body="Need a quote",
        thread_id="t1",
    )
    r = await dispatch_inbound(msg, store=store, workflow="triage")
    assert r.created is True
    assert r.skipped is False
    assert r.interaction_id > 0
    assert r.error is None
    item = store.get_interaction(r.interaction_id)
    assert item is not None
    assert item.subject == "Hi"


@pytest.mark.asyncio
async def test_dispatch_skip_duplicate(store: SqliteHistoryStore) -> None:
    msg = InboundMessage(external_id="dup", from_email="x@y.com", body="one")
    r1 = await dispatch_inbound(msg, store=store)
    r2 = await dispatch_inbound(msg, store=store, skip_if_exists=True)
    assert r1.created is True
    assert r2.created is False
    assert r2.skipped is True
    assert r2.interaction_id == r1.interaction_id


@dataclass
class _Run:
    run_id: str


class _Engine:
    def __init__(self) -> None:
        self._last_run = None
        self.calls = 0

    async def run(self, flow, input=None, deps=None):
        self.calls += 1
        self._last_run = _Run("run_test_001")
        return {"ok": True, "input": input}


@pytest.mark.asyncio
async def test_dispatch_with_mock_engine(store: SqliteHistoryStore) -> None:
    engine = _Engine()
    msg = InboundMessage(external_id="m2", from_email="c@d.com", body="go")
    r = await dispatch_inbound(
        msg,
        store=store,
        engine=engine,
        flow=object(),
        workflow="wf",
    )
    assert r.created is True
    assert engine.calls == 1
    assert r.run_id == "run_test_001"
    assert store.get_by_run_id("run_test_001") is not None
