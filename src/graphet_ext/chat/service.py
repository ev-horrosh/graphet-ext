"""Run one chat turn through the chat_kb graphet workflow."""

from __future__ import annotations

import asyncio
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphet_ext.chat.store import ChatLogStore

# Repo root (…/graphet-ext) so `agents.chat_kb` imports work when installed editable
_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


@dataclass
class ChatTurn:
    session_id: str
    reply: str
    used_knowledge: bool = False
    used_calculation: bool = False
    calculation_notes: str = ""
    run_id: str | None = None


@dataclass
class ChatService:
    """Session memory + WorkflowEngine turns against ``chat_kb``.

    Durable log (optional): pass ``db_path`` / ``store`` so each turn is appended
    with session_id, timestamp, role, and content.
    """

    kb_root: str | Path = "kb"
    runs_dir: str | Path = "runs"
    model: str | None = None
    max_history_turns: int = 8
    workflow_yaml: Path | None = None
    db_path: str | Path | None = "data/chat.sqlite"
    store: ChatLogStore | None = None
    # Injected for tests
    engine: Any = None
    flow: Any = None
    reply_fn: Any | None = None  # async (text, history, kb_root) -> str for tests

    _sessions: dict[str, list[dict[str, str]]] = field(default_factory=dict, repr=False)
    _flow_cache: Any = field(default=None, repr=False, init=False)
    _engine_cache: Any = field(default=None, repr=False, init=False)
    _store: ChatLogStore | None = field(default=None, repr=False, init=False)

    def __post_init__(self) -> None:
        if self.store is not None:
            self._store = self.store
        elif self.db_path is not None:
            self._store = ChatLogStore(self.db_path)
        else:
            self._store = None

    @property
    def log(self) -> ChatLogStore | None:
        return self._store

    def _spec_path(self) -> Path:
        if self.workflow_yaml is not None:
            return Path(self.workflow_yaml)
        return _REPO_ROOT / "agents" / "chat_kb.yaml"

    def _ensure_flow(self) -> Any:
        if self.flow is not None:
            return self.flow
        if self._flow_cache is not None:
            return self._flow_cache
        import agents.chat_kb.functions  # noqa: F401 — register steps
        from graphet import WorkflowCompiler
        from graphet.specs import load_workflow_spec

        self._flow_cache = WorkflowCompiler().compile(load_workflow_spec(self._spec_path()))
        return self._flow_cache

    def _ensure_engine(self) -> Any:
        if self.engine is not None:
            return self.engine
        if self._engine_cache is not None:
            return self._engine_cache
        from graphet.persistence import FilePersistence
        from graphet.runtime.engine import WorkflowEngine

        self._engine_cache = WorkflowEngine(FilePersistence(Path(self.runs_dir).resolve()))
        return self._engine_cache

    def history_blurb(self, session_id: str) -> str:
        turns = self._sessions.get(session_id) or []
        if not turns:
            return ""
        lines = []
        for t in turns[-self.max_history_turns :]:
            role = t.get("role", "user")
            content = (t.get("content") or "").strip()
            if content:
                lines.append(f"{role}: {content}")
        return "\n".join(lines)

    def append_turn(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        used_knowledge: bool = False,
        used_calculation: bool = False,
        persist: bool = True,
    ) -> None:
        body = content.strip()
        self._sessions.setdefault(session_id, []).append(
            {"role": role, "content": body}
        )
        # Cap in-memory turns
        max_keep = self.max_history_turns * 2
        if len(self._sessions[session_id]) > max_keep:
            self._sessions[session_id] = self._sessions[session_id][-max_keep:]

        if persist and self._store is not None and body:
            try:
                self._store.append(
                    session_id=session_id,
                    role=role,
                    content=body,
                    used_knowledge=used_knowledge,
                    used_calculation=used_calculation,
                )
            except Exception:
                # Never fail the chat UX on logging errors
                pass

    async def handle_turn(
        self,
        message: str,
        *,
        session_id: str | None = None,
    ) -> ChatTurn:
        text = (message or "").strip()
        if not text:
            raise ValueError("message is required")
        sid = (session_id or "").strip() or str(uuid.uuid4())
        history = self.history_blurb(sid)

        if self.reply_fn is not None:
            reply = await self.reply_fn(text, history, str(self.kb_root))
            used = bool(reply)
            self.append_turn(sid, "user", text)
            self.append_turn(
                sid,
                "assistant",
                reply,
                used_knowledge=used,
                used_calculation=False,
            )
            return ChatTurn(
                session_id=sid,
                reply=reply,
                used_knowledge=used,
                used_calculation=False,
                calculation_notes="",
            )

        from agents.chat_kb.models import ChatInput

        @dataclass
        class _Deps:
            kb_root: str
            model: str | None = None

        deps = _Deps(kb_root=str(self.kb_root), model=self.model)
        flow = self._ensure_flow()
        engine = self._ensure_engine()
        result = await engine.run(
            flow,
            input=ChatInput(text=text, session_id=sid, history_blurb=history),
            deps=deps,
        )
        reply = ""
        used = False
        used_calc = False
        calc_notes = ""
        if result is not None:
            reply = getattr(result, "result", None) or str(result) or ""
            used = bool(getattr(result, "used_knowledge", False))
            used_calc = bool(getattr(result, "used_calculation", False))
            calc_notes = getattr(result, "calculation_notes", None) or ""
        run_id = None
        self.append_turn(sid, "user", text)
        self.append_turn(
            sid,
            "assistant",
            reply,
            used_knowledge=used,
            used_calculation=used_calc,
        )
        return ChatTurn(
            session_id=sid,
            reply=reply,
            used_knowledge=used,
            used_calculation=used_calc,
            calculation_notes=calc_notes,
            run_id=run_id,
        )

    def handle_turn_sync(self, message: str, *, session_id: str | None = None) -> ChatTurn:
        return asyncio.run(self.handle_turn(message, session_id=session_id))
