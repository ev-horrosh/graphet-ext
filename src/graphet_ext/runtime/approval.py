"""Pure approval inbox handlers (optional FastAPI routes separately)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from graphet_ext.runtime.gates import WaitingGate, list_waiting_gates, resume_waiting_gate

Decision = Literal["approve", "reject"]


def _gate_to_dict(g: WaitingGate) -> dict[str, Any]:
    return {
        "workflow": g.workflow,
        "run_id": g.run_id,
        "node_name": g.node_name,
        "approve_to": g.approve_to,
        "reject_to": g.reject_to,
        "status": g.status,
        "key": g.key,
        "run_dir": str(g.run_dir),
        "state_preview": dict(g.state_preview),
    }


def list_inbox(
    runs_dir: str | Path,
    *,
    workflow: str | None = None,
) -> list[dict[str, Any]]:
    """Serializable list of waiting gates for UIs/APIs."""
    return [_gate_to_dict(g) for g in list_waiting_gates(runs_dir, workflow=workflow)]


def get_gate(
    runs_dir: str | Path,
    workflow: str,
    run_id: str,
    node_name: str,
) -> dict[str, Any] | None:
    """Load one gate artifact + waiting metadata, or None if missing."""
    root = Path(runs_dir)
    gate_path = root / workflow / run_id / "human_gates" / node_name / "gate.json"
    if not gate_path.is_file():
        return None
    try:
        payload = json.loads(gate_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    out = {
        "workflow": workflow,
        "run_id": run_id,
        "node_name": node_name,
        "gate_path": str(gate_path),
        "run_dir": str(root / workflow / run_id),
        "status": payload.get("status"),
        "approve_to": payload.get("approve_to"),
        "reject_to": payload.get("reject_to"),
        "decision": payload.get("decision"),
        "state": payload.get("state"),
    }
    return out


async def decide_gate(
    engine: Any,
    flow: Any,
    runs_dir: str | Path,
    *,
    workflow: str,
    run_id: str,
    node_name: str,
    decision: Decision,
    edited_state: dict[str, Any] | None = None,
    deps: Any = None,
) -> dict[str, Any]:
    """Approve or reject a waiting gate via the engine.

    Returns ``{ok, status, output, error?}``.
    """
    if decision not in ("approve", "reject"):
        return {"ok": False, "status": "error", "output": None, "error": "decision must be approve|reject"}

    detail = get_gate(runs_dir, workflow, run_id, node_name)
    if detail is None:
        return {"ok": False, "status": "not_found", "output": None, "error": "gate not found"}
    if detail.get("status") != "waiting":
        return {
            "ok": False,
            "status": str(detail.get("status") or "unknown"),
            "output": None,
            "error": f"gate is not waiting (status={detail.get('status')})",
        }

    gate = WaitingGate(
        workflow=workflow,
        run_id=run_id,
        node_name=node_name,
        run_dir=Path(detail["run_dir"]),
        gate_path=Path(detail["gate_path"]),
        approve_to=detail.get("approve_to"),
        reject_to=detail.get("reject_to"),
        status="waiting",
    )
    try:
        output = await resume_waiting_gate(
            engine,
            flow,
            gate,
            decision=decision,
            edited_state=edited_state,
            deps=deps,
        )
        status = "gate:waiting" if output is None else "completed"
        return {"ok": True, "status": status, "output": output, "error": None}
    except Exception as exc:
        return {"ok": False, "status": "error", "output": None, "error": str(exc)}
