"""SendPort + history logging."""

from __future__ import annotations

from pathlib import Path

import pytest

from graphet_ext.history.send import HistoryLoggingSendPort, NoopSendPort
from graphet_ext.history.sqlite import SqliteHistoryStore


@pytest.fixture
def store(tmp_path: Path) -> SqliteHistoryStore:
    s = SqliteHistoryStore(tmp_path / "h.db")
    s.migrate()
    return s


@pytest.mark.asyncio
async def test_noop_send() -> None:
    port = NoopSendPort()
    rid = await port.send(to="a@b.com", subject="Hi", body="Hello")
    assert rid.startswith("noop:")
    assert len(port.sent) == 1
    assert port.sent[0]["to"] == "a@b.com"


@pytest.mark.asyncio
async def test_history_logging_insert(store: SqliteHistoryStore) -> None:
    inner = NoopSendPort()
    port = HistoryLoggingSendPort(store, inner, workflow="triage")
    await port.send(
        to="cust@x.com",
        subject="Quote",
        body="About $100",
        meta={"intent": "pricing"},
    )
    recent = store.recent("cust@x.com")
    assert len(recent) == 1
    assert recent[0].status == "sent"
    assert recent[0].final_reply == "About $100"
    assert recent[0].intent == "pricing"


@pytest.mark.asyncio
async def test_history_logging_update_existing(store: SqliteHistoryStore) -> None:
    iid, _ = store.get_or_create_inbound(
        email="c@c.com",
        external_id="in-1",
        subject="Need help",
    )
    inner = NoopSendPort()
    port = HistoryLoggingSendPort(store, inner)
    await port.send(
        to="c@c.com",
        subject="Re: Need help",
        body="Here you go",
        meta={"interaction_id": iid, "run_id": "run_x"},
    )
    item = store.get_interaction(iid)
    assert item is not None
    assert item.status == "sent"
    assert item.final_reply == "Here you go"
    assert item.run_id == "run_x"
