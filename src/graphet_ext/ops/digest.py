"""Waiting-gates digest for owner notification."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphet_ext.runtime.gates import list_waiting_gates


@dataclass
class DigestResult:
    count: int = 0
    body: str = ""
    gates: list[dict[str, Any]] = field(default_factory=list)
    receipt: str | None = None


def format_gates_digest(
    runs_dir: str | Path,
    *,
    workflow: str | None = None,
    base_url: str | None = None,
) -> DigestResult:
    """Build a plain-text digest of waiting human gates."""
    gates = list_waiting_gates(runs_dir, workflow=workflow)
    lines = [
        f"Waiting approvals: {len(gates)}",
        "",
    ]
    serial: list[dict[str, Any]] = []
    for g in gates:
        preview = g.state_preview.get("draft") or g.state_preview.get("draft_reply") or ""
        line = f"- {g.key}"
        if preview:
            line += f"\n  draft: {str(preview)[:120]}"
        if base_url:
            line += f"\n  open: {base_url.rstrip('/')}/approvals/{g.workflow}/{g.run_id}/{g.node_name}"
        lines.append(line)
        serial.append(
            {
                "key": g.key,
                "workflow": g.workflow,
                "run_id": g.run_id,
                "node_name": g.node_name,
                "preview": str(preview)[:200],
            }
        )
    if not gates:
        lines.append("(none)")
    body = "\n".join(lines)
    return DigestResult(count=len(gates), body=body, gates=serial)


async def send_gates_digest(
    runs_dir: str | Path,
    send: Any,
    *,
    to: str,
    workflow: str | None = None,
    base_url: str | None = None,
    subject: str | None = None,
) -> DigestResult:
    """Format digest and send via a SendPort-like object."""
    dig = format_gates_digest(runs_dir, workflow=workflow, base_url=base_url)
    if dig.count == 0:
        dig.receipt = "skip:empty"
        return dig
    subj = subject or f"[graphet] {dig.count} waiting approval(s)"
    dig.receipt = await send.send(to=to, subject=subj, body=dig.body)
    return dig
