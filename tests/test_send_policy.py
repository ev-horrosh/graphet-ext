"""Outbound send policy."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from graphet_ext.history.policy import PolicySendPort, SendPolicy, evaluate_send_policy
from graphet_ext.history.send import NoopSendPort
from graphet_ext.history.sqlite import SqliteHistoryStore


def test_evaluate_blocked_domain() -> None:
    p = SendPolicy(blocked_domains={"spam.com"})
    d = evaluate_send_policy(p, to="x@spam.com", body="hi")
    assert d.allowed is False
    assert "blocked_domain" in d.reason


def test_evaluate_amount() -> None:
    p = SendPolicy(max_auto_amount=100.0)
    d = evaluate_send_policy(p, to="a@b.com", body="x", meta={"amount": 500})
    assert d.allowed is False
    assert d.require_human is True


def test_evaluate_risk() -> None:
    p = SendPolicy(require_human_if_risk=True)
    d = evaluate_send_policy(p, to="a@b.com", body="x", meta={"risk": "high"})
    assert d.require_human is True
    assert d.allowed is False


def test_evaluate_quiet_hours() -> None:
    p = SendPolicy(quiet_hours=(22, 7), timezone="UTC")
    now = datetime(2026, 7, 16, 23, 0, tzinfo=ZoneInfo("UTC"))
    d = evaluate_send_policy(p, to="a@b.com", body="x", now=now)
    assert d.allowed is False
    assert "quiet_hours" in d.reason


def test_evaluate_ok() -> None:
    p = SendPolicy(max_auto_amount=1000.0)
    d = evaluate_send_policy(
        p, to="a@b.com", body="ok", meta={"amount": 50, "risk": "low"}
    )
    assert d.allowed is True


@pytest.mark.asyncio
async def test_policy_send_port_blocks(tmp_path: Path) -> None:
    store = SqliteHistoryStore(tmp_path / "h.db")
    store.migrate()
    iid, _ = store.get_or_create_inbound(
        email="a@b.com", external_id="in1", subject="q"
    )
    inner = NoopSendPort()
    port = PolicySendPort(
        inner,
        SendPolicy(max_auto_amount=10.0),
        store=store,
    )
    receipt = await port.send(
        to="a@b.com",
        body="big quote",
        meta={"amount": 999, "interaction_id": iid},
    )
    assert receipt.startswith("policy:")
    assert len(inner.sent) == 0
    item = store.get_interaction(iid)
    assert item is not None
    assert item.status == "waiting_approval"


@pytest.mark.asyncio
async def test_policy_send_port_allows() -> None:
    inner = NoopSendPort()
    port = PolicySendPort(inner, SendPolicy())
    rid = await port.send(to="a@b.com", body="hi")
    assert rid.startswith("noop:")
    assert len(inner.sent) == 1
