"""Approval pure handlers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from graphet_ext.runtime.approval import decide_gate, get_gate, list_inbox


def _write_gate(runs: Path, wf: str, run_id: str, node: str, status: str = "waiting") -> None:
    d = runs / wf / run_id / "human_gates" / node
    d.mkdir(parents=True, exist_ok=True)
    (d / "gate.json").write_text(
        json.dumps(
            {
                "node": node,
                "status": status,
                "approve_to": "finish",
                "reject_to": "revise",
                "state": {"draft": "hello"},
            }
        ),
        encoding="utf-8",
    )


def test_list_and_get(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    _write_gate(runs, "triage", "run_1", "human_review")
    _write_gate(runs, "triage", "run_2", "human_review", status="approved")
    inbox = list_inbox(runs)
    assert len(inbox) == 1
    assert inbox[0]["run_id"] == "run_1"
    detail = get_gate(runs, "triage", "run_1", "human_review")
    assert detail is not None
    assert detail["status"] == "waiting"
    assert detail["state"]["draft"] == "hello"
    assert get_gate(runs, "triage", "missing", "human_review") is None


class _Engine:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def resume_human_gate(self, flow, run_id, *, node_name, decision, edited_state=None, deps=None):
        self.calls.append(
            {
                "run_id": run_id,
                "node_name": node_name,
                "decision": decision,
                "edited_state": edited_state,
            }
        )
        return {"done": True}


@pytest.mark.asyncio
async def test_decide_gate(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    _write_gate(runs, "triage", "run_1", "human_review")
    engine = _Engine()
    out = await decide_gate(
        engine,
        object(),
        runs,
        workflow="triage",
        run_id="run_1",
        node_name="human_review",
        decision="approve",
        edited_state={"draft": "edited"},
    )
    assert out["ok"] is True
    assert out["status"] == "completed"
    assert engine.calls[0]["decision"] == "approve"
    assert engine.calls[0]["edited_state"]["draft"] == "edited"
