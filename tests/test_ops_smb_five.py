"""SMB ops five: init, doctor, webhooks, smtp config, approval tokens, gc, digest."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from graphet_ext.cli import main as cli_main
from graphet_ext.history.smtp_send import SmtpSendPort
from graphet_ext.inbound.webhooks import parse_mailgun, parse_postmark, parse_webhook
from graphet_ext.ops.digest import format_gates_digest
from graphet_ext.ops.doctor import run_doctor
from graphet_ext.ops.init_project import init_project
from graphet_ext.ops.retention import gc_runs
from graphet_ext.runtime.approval_ui import make_token, render_inbox_html, verify_token


def test_init_and_doctor(tmp_path: Path) -> None:
    r = init_project(tmp_path, with_sample_kb=True)
    assert (tmp_path / "data").is_dir()
    assert (tmp_path / "runs").is_dir()
    assert (tmp_path / "kb" / "hours" / "business-hours.md").is_file()
    assert (tmp_path / ".env.example").is_file()
    assert "data/" in r.created or any(c.startswith("data") for c in r.created)

    report = run_doctor(root=tmp_path, require_openai=False)
    assert report.ok, report.format()
    assert "ALL OK" in report.format()


def test_init_skips_existing(tmp_path: Path) -> None:
    init_project(tmp_path)
    r2 = init_project(tmp_path)
    assert r2.skipped


def test_webhooks_mailgun_postmark_form() -> None:
    mg = parse_mailgun(
        {
            "sender": "Jordan <jordan@acme.com>",
            "subject": "No heat",
            "body-plain": "Please help",
            "Message-Id": "<abc@mail>",
        }
    )
    assert mg.from_email == "jordan@acme.com"
    assert mg.external_id == "<abc@mail>"
    assert "help" in mg.body

    pm = parse_postmark(
        {
            "MessageID": "pm-1",
            "FromFull": {"Email": "a@b.com", "Name": "A"},
            "Subject": "Hi",
            "TextBody": "Body",
        }
    )
    assert pm.from_email == "a@b.com"
    assert pm.external_id == "pm-1"

    form = parse_webhook(
        {"email": "x@y.com", "message": "Quote please", "subject": "Q"},
        provider="form",
    )
    assert form.from_email == "x@y.com"
    assert form.channel == "form"


def test_smtp_from_env() -> None:
    port = SmtpSendPort.from_env(
        {
            "SMTP_HOST": "smtp.example.com",
            "SMTP_PORT": "587",
            "SMTP_USER": "u",
            "SMTP_PASSWORD": "p",
            "SMTP_FROM": "shop@example.com",
        }
    )
    assert port.host == "smtp.example.com"
    assert port.from_addr == "shop@example.com"


def test_approval_tokens_and_html(tmp_path: Path) -> None:
    secret = "test-secret"
    t = make_token(secret, workflow="wf", run_id="r1", node_name="g", decision="approve")
    assert verify_token(secret, t, workflow="wf", run_id="r1", node_name="g", decision="approve")
    assert not verify_token(secret, t, workflow="wf", run_id="r1", node_name="g", decision="reject")

    gate = tmp_path / "wf" / "r1" / "human_gates" / "g"
    gate.mkdir(parents=True)
    (gate / "gate.json").write_text(
        json.dumps({"status": "waiting", "state": {"draft": "hello"}}),
        encoding="utf-8",
    )
    html_out = render_inbox_html(tmp_path, secret=secret)
    assert "Waiting approvals" in html_out
    assert "wf/r1/g" in html_out


def test_gc_and_digest(tmp_path: Path) -> None:
    import os
    import time

    runs = tmp_path / "runs"
    old = runs / "wf" / "run_old"
    new = runs / "wf" / "run_new"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    # age old dir
    old_t = time.time() - 40 * 86400
    os.utime(old, (old_t, old_t))

    dry = gc_runs(runs, days=30, dry_run=True)
    assert any("run_old" in x for x in dry.removed)
    assert dry.kept >= 1

    live = gc_runs(runs, days=30, dry_run=False)
    assert not old.exists()
    assert new.exists()
    assert any("run_old" in x for x in live.removed)

    # digest empty / with gate
    gdir = new / "human_gates" / "review"
    gdir.mkdir(parents=True)
    (gdir / "gate.json").write_text(
        json.dumps({"status": "waiting", "state": {"draft": "x"}}),
        encoding="utf-8",
    )
    dig = format_gates_digest(runs)
    assert dig.count == 1
    assert "wf/run_new/review" in dig.body


def test_cli_init_doctor(tmp_path: Path) -> None:
    assert cli_main(["init", str(tmp_path)]) == 0
    assert cli_main(["doctor", "--root", str(tmp_path)]) == 0
