"""Human-gate inbox helpers (filesystem only, no engine)."""

from __future__ import annotations

import json
from pathlib import Path

from graphet_ext.runtime.gates import WaitingGate, list_waiting_gates


def _write_gate(
    runs: Path,
    workflow: str,
    run_id: str,
    node: str,
    *,
    status: str = "waiting",
    state: dict | None = None,
) -> Path:
    gate_dir = runs / workflow / run_id / "human_gates" / node
    gate_dir.mkdir(parents=True, exist_ok=True)
    path = gate_dir / "gate.json"
    path.write_text(
        json.dumps(
            {
                "node": node,
                "status": status,
                "approve_to": "finish",
                "reject_to": "revise",
                "state": state or {"draft": "please review this"},
            }
        ),
        encoding="utf-8",
    )
    return path


def test_list_waiting_gates(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    _write_gate(runs, "email_triage", "run_1", "human_review")
    _write_gate(runs, "email_triage", "run_2", "human_review", status="approved")
    _write_gate(runs, "quotes", "run_a", "owner_gate", state={"draft_reply": "ok"})

    waiting = list_waiting_gates(runs)
    assert len(waiting) == 2
    keys = {g.key for g in waiting}
    assert "email_triage/run_1/human_review" in keys
    assert "quotes/run_a/owner_gate" in keys
    assert all(isinstance(g, WaitingGate) for g in waiting)
    assert waiting[0].approve_to == "finish" or any(g.approve_to == "finish" for g in waiting)

    only_email = list_waiting_gates(runs, workflow="email_triage")
    assert len(only_email) == 1
    assert only_email[0].run_id == "run_1"
    assert "draft" in only_email[0].state_preview


def test_list_waiting_empty(tmp_path: Path) -> None:
    assert list_waiting_gates(tmp_path / "missing") == []
