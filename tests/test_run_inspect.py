"""Run forensics inspect."""

from __future__ import annotations

import json
from pathlib import Path

from graphet_ext.history.sqlite import SqliteHistoryStore
from graphet_ext.runtime.inspect import format_run_report, inspect_run


def _seed_run(runs: Path, wf: str, run_id: str) -> Path:
    rd = runs / wf / run_id
    rd.mkdir(parents=True)
    (rd / "input.json").write_text("{}", encoding="utf-8")
    (rd / "checkpoint.json").write_text(
        json.dumps({"last_node": "draft", "status": "running"}),
        encoding="utf-8",
    )
    events = rd / "events.jsonl"
    events.write_text(
        "\n".join(
            [
                json.dumps({"seq": 1, "type": "workflow.started", "node": None}),
                json.dumps({"seq": 2, "type": "step.finished", "node": "extract"}),
                json.dumps({"seq": 3, "type": "human_gate.waiting", "node": "human_review"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    gdir = rd / "human_gates" / "human_review"
    gdir.mkdir(parents=True)
    (gdir / "gate.json").write_text(
        json.dumps({"status": "waiting", "node": "human_review"}),
        encoding="utf-8",
    )
    return rd


def test_inspect_run(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    _seed_run(runs, "triage", "run_abc")
    store = SqliteHistoryStore(tmp_path / "h.db")
    store.migrate()
    cid = store.upsert_contact("a@b.com")
    iid = store.insert_interaction(contact_id=cid, status="waiting_approval", subject="X")
    store.set_run_id(iid, "run_abc")

    report = inspect_run(runs, "triage", "run_abc", store=store)
    assert report.error is None
    assert report.has_input is True
    assert report.checkpoint is not None
    assert report.checkpoint["last_node"] == "draft"
    assert len(report.events) == 3
    assert len(report.gates) == 1
    assert report.gates[0]["status"] == "waiting"
    assert report.interaction is not None
    assert report.interaction.interaction_id == iid

    text = format_run_report(report)
    assert "run_abc" in text
    assert "human_gate.waiting" in text or "events" in text


def test_inspect_missing(tmp_path: Path) -> None:
    report = inspect_run(tmp_path / "runs", "wf", "nope")
    assert report.error is not None
