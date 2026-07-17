"""Forensic inspection of graphet FilePersistence run directories."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphet_ext.history.types import HistoryItem


@dataclass
class RunReport:
    """Structured view of one workflow run on disk."""

    workflow: str
    run_id: str
    run_dir: Path
    checkpoint: dict[str, Any] | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    gates: list[dict[str, Any]] = field(default_factory=list)
    has_output: bool = False
    has_input: bool = False
    interaction: HistoryItem | None = None
    error: str | None = None


def inspect_run(
    runs_dir: str | Path,
    workflow: str,
    run_id: str,
    *,
    store: Any | None = None,
    max_events: int = 200,
) -> RunReport:
    """Load checkpoint, events, gates, and optional history row for a run."""
    run_dir = Path(runs_dir) / workflow / run_id
    report = RunReport(workflow=workflow, run_id=run_id, run_dir=run_dir)
    if not run_dir.is_dir():
        report.error = f"run directory not found: {run_dir}"
        return report

    report.has_input = (run_dir / "input.json").is_file()
    report.has_output = (run_dir / "output.json").is_file()

    cp = run_dir / "checkpoint.json"
    if cp.is_file():
        try:
            report.checkpoint = json.loads(cp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            report.checkpoint = {"error": str(exc)}

    events_path = run_dir / "events.jsonl"
    if events_path.is_file():
        report.events = _read_jsonl(events_path, max_lines=max_events)

    gates_dir = run_dir / "human_gates"
    if gates_dir.is_dir():
        for node_dir in sorted(p for p in gates_dir.iterdir() if p.is_dir()):
            gate_path = node_dir / "gate.json"
            if not gate_path.is_file():
                continue
            try:
                payload = json.loads(gate_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                payload = {"error": str(exc)}
            if isinstance(payload, dict):
                payload = {**payload, "node_name": node_dir.name}
            report.gates.append(payload if isinstance(payload, dict) else {"raw": payload})

    if store is not None and hasattr(store, "get_by_run_id"):
        try:
            report.interaction = store.get_by_run_id(run_id)
        except Exception:
            report.interaction = None

    return report


def format_run_report(report: RunReport, *, max_chars: int = 8000) -> str:
    """Human-readable multi-line report for CLI / logs."""
    lines = [
        f"Run {report.workflow}/{report.run_id}",
        f"dir: {report.run_dir}",
    ]
    if report.error:
        lines.append(f"ERROR: {report.error}")
        return "\n".join(lines)

    lines.append(f"input: {'yes' if report.has_input else 'no'}  output: {'yes' if report.has_output else 'no'}")
    if report.checkpoint:
        lines.append(
            f"checkpoint: last_node={report.checkpoint.get('last_node')} "
            f"status={report.checkpoint.get('status')}"
        )
    if report.interaction is not None:
        i = report.interaction
        lines.append(
            f"interaction: id={i.interaction_id} status={i.status} "
            f"subject={(i.subject or '')[:50]}"
        )
    if report.gates:
        lines.append(f"gates ({len(report.gates)}):")
        for g in report.gates:
            lines.append(
                f"  - {g.get('node_name') or g.get('node')}: status={g.get('status')} "
                f"decision={g.get('decision')}"
            )
    if report.events:
        lines.append(f"events (last {len(report.events)}):")
        for ev in report.events[-50:]:
            et = ev.get("type") or ev.get("event_type") or "?"
            node = ev.get("node") or ""
            seq = ev.get("seq", "")
            lines.append(f"  [{seq}] {et} {node}".rstrip())

    body = "\n".join(lines)
    if len(body) <= max_chars:
        return body
    return body[: max(0, max_chars - 14)] + "\n…[truncated]"


def _read_jsonl(path: Path, *, max_lines: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict):
                    rows.append(obj)
    except OSError:
        return rows
    if len(rows) > max_lines:
        return rows[-max_lines:]
    return rows
