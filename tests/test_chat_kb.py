"""chat_kb workflow + HTTP chat API (no live LLM)."""

from __future__ import annotations

import importlib
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from graphet_ext.chat.server import make_handler
from graphet_ext.chat.service import ChatService
from graphet_ext.workflow.verify import compile_generated_yaml
from graphet_ext.workflow.yaml_creator import validate_workflow_yaml
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "agents"


def test_chat_kb_yaml_compiles() -> None:
    text = (AGENTS / "chat_kb.yaml").read_text(encoding="utf-8")
    ok, errors, _ = validate_workflow_yaml(text)
    assert ok, errors
    vr = compile_generated_yaml(text)
    assert vr.ok, vr.errors


def test_chat_kb_package_imports() -> None:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    mod = importlib.import_module("agents.chat_kb.functions")
    assert hasattr(mod, "chat_finish")


@pytest.mark.asyncio
async def test_chat_service_with_stub_reply(tmp_path: Path) -> None:
    async def fake(text: str, history: str, kb_root: str) -> str:
        return f"echo:{text}|hist={bool(history)}"

    db = tmp_path / "chat.sqlite"
    svc = ChatService(reply_fn=fake, kb_root="kb", db_path=db)
    t1 = await svc.handle_turn("hours?", session_id="s1")
    assert t1.session_id == "s1"
    assert t1.reply.startswith("echo:hours?")
    t2 = await svc.handle_turn("and pricing?", session_id="s1")
    assert "hist=True" in t2.reply  # second turn sees history

    # Durable log: session_id + time + content
    assert svc.log is not None
    rows = svc.log.list_session("s1")
    assert len(rows) == 4  # user, assistant, user, assistant
    assert rows[0].role == "user" and rows[0].content == "hours?"
    assert rows[0].created_at
    assert rows[1].role == "assistant"
    questions = list(svc.log.iter_user_questions(limit=10))
    assert any(q.content == "hours?" for q in questions)


def test_chat_log_store_standalone(tmp_path: Path) -> None:
    from graphet_ext.chat.store import ChatLogStore

    store = ChatLogStore(tmp_path / "c.sqlite")
    store.append(session_id="abc", role="user", content="What are your hours?")
    store.append(session_id="abc", role="assistant", content="Mon–Fri 8–5.")
    store.append(session_id="xyz", role="user", content="Pricing?")
    sessions = store.list_sessions()
    assert len(sessions) == 2
    recent = store.recent(limit=5, role="user")
    assert len(recent) == 2
    store.close()


def test_chat_http_endpoints() -> None:
    async def fake(text: str, history: str, kb_root: str) -> str:
        return f"ok:{text}"

    svc = ChatService(
        reply_fn=fake,
        kb_root=str(ROOT / "kb" / "starters"),
        db_path=None,  # HTTP test: no disk dependency
    )
    handler = make_handler(svc)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(f"{base}/health", timeout=5) as r:
            health = json.loads(r.read().decode())
        assert health["ok"] is True

        with urllib.request.urlopen(f"{base}/widget.js", timeout=5) as r:
            js = r.read().decode()
        assert "GraphetChat" in js
        assert "/v1/chat" in js
        assert "showTyping" in js
        assert "graphet-typing-bubble" in js
        assert "graphet-chat-bounce" in js

        with urllib.request.urlopen(f"{base}/", timeout=5) as r:
            html = r.read().decode()
        assert "widget.js" in html

        req = urllib.request.Request(
            f"{base}/v1/chat",
            data=json.dumps({"message": "hello", "session_id": "t1"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            body = json.loads(r.read().decode())
        assert body["reply"] == "ok:hello"
        assert body["session_id"] == "t1"

        # empty message → 400
        bad = urllib.request.Request(
            f"{base}/v1/chat",
            data=json.dumps({"message": "  "}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as ei:
            urllib.request.urlopen(bad, timeout=5)
        assert ei.value.code == 400
    finally:
        server.shutdown()
