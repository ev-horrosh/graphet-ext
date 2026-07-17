"""Human-gate inbox helpers over graphet FilePersistence run trees.

Scans ``runs/<workflow>/<run_id>/human_gates/<node>/gate.json`` for
``status: waiting`` entries. Resume delegates to ``WorkflowEngine.resume_human_gate``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class WaitingGate:
    """One human gate paused for review."""

    workflow: str
    run_id: str
    node_name: str
    run_dir: Path
    gate_path: Path
    approve_to: str | None = None
    reject_to: str | None = None
    status: str = "waiting"
    # Optional light preview (not full state dump)
    state_preview: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.workflow}/{self.run_id}/{self.node_name}"


def list_waiting_gates(
    runs_dir: str | Path,
    *,
    workflow: str | None = None,
) -> list[WaitingGate]:
    """Scan a FilePersistence base dir for gates with status ``waiting``.

    Args:
        runs_dir: Root of graphet runs (e.g. ``Path("runs")``).
        workflow: If set, only scan that workflow subfolder.

    Returns:
        Waiting gates sorted by workflow, run_id, node_name.
    """
    root = Path(runs_dir)
    if not root.is_dir():
        return []

    found: list[WaitingGate] = []
    workflow_dirs = [root / workflow] if workflow else sorted(p for p in root.iterdir() if p.is_dir())

    for wf_dir in workflow_dirs:
        if not wf_dir.is_dir():
            continue
        wf_name = wf_dir.name
        for run_dir in sorted(p for p in wf_dir.iterdir() if p.is_dir()):
            gates_dir = run_dir / "human_gates"
            if not gates_dir.is_dir():
                continue
            for node_dir in sorted(p for p in gates_dir.iterdir() if p.is_dir()):
                gate_path = node_dir / "gate.json"
                if not gate_path.is_file():
                    continue
                try:
                    payload = json.loads(gate_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if not isinstance(payload, dict):
                    continue
                if str(payload.get("status") or "") != "waiting":
                    continue
                state = payload.get("state")
                preview: dict[str, Any] = {}
                if isinstance(state, dict):
                    # Keep a small, safe preview for inbox UIs
                    for k in ("draft", "draft_reply", "subject", "intent", "note", "final_reply"):
                        if k in state and state[k] is not None:
                            val = state[k]
                            preview[k] = val if not isinstance(val, str) else val[:200]
                found.append(
                    WaitingGate(
                        workflow=wf_name,
                        run_id=run_dir.name,
                        node_name=node_dir.name,
                        run_dir=run_dir,
                        gate_path=gate_path,
                        approve_to=payload.get("approve_to"),
                        reject_to=payload.get("reject_to"),
                        status="waiting",
                        state_preview=preview,
                    )
                )
    return found


async def resume_waiting_gate(
    engine: Any,
    flow: Any,
    gate: WaitingGate,
    *,
    decision: str,
    edited_state: dict[str, Any] | None = None,
    deps: Any = None,
) -> Any:
    """Resume a gate listed by :func:`list_waiting_gates`.

    Thin wrapper around ``engine.resume_human_gate`` with typed gate metadata.
    ``decision`` is typically ``\"approve\"`` or ``\"reject\"``.
    """
    return await engine.resume_human_gate(
        flow,
        gate.run_id,
        node_name=gate.node_name,
        decision=decision,
        edited_state=edited_state,
        deps=deps,
    )
