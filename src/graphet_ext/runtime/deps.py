"""App dependency bag + settings from env (Tier B)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from graphet_ext.env import load_env
from graphet_ext.history.sqlite import SqliteHistoryStore


@dataclass
class ExtSettings:
    """Runtime settings for graphet-ext apps."""

    model: str = "openai:gpt-5.4-nano"
    strong_model: str | None = None
    kb_root: str = "kb"
    runs_dir: str = "runs"
    db_path: str = "data/app.db"
    workflow: str | None = None


def load_settings(
    *,
    env: Mapping[str, str] | None = None,
    load_dotenv: bool = True,
) -> ExtSettings:
    """Build settings from process env (or *env* mapping)."""
    if load_dotenv:
        load_env()
    e = env if env is not None else os.environ
    strong = e.get("GRAPHET_STRONG_MODEL") or e.get("GRAPHET_YAML_MODEL_STRONG")
    return ExtSettings(
        model=e.get("GRAPHET_YAML_MODEL") or e.get("GRAPHET_MODEL") or "openai:gpt-5.4-nano",
        strong_model=strong or None,
        kb_root=e.get("GRAPHET_KB_ROOT") or "kb",
        runs_dir=e.get("GRAPHET_RUNS_DIR") or "runs",
        db_path=e.get("GRAPHET_DB_PATH") or "data/app.db",
        workflow=e.get("GRAPHET_WORKFLOW") or None,
    )


def require_openai_key(*, env: Mapping[str, str] | None = None) -> None:
    """Raise ``RuntimeError`` if OPENAI_API_KEY is missing."""
    e = env if env is not None else os.environ
    if not (e.get("OPENAI_API_KEY") or "").strip():
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Add it to .env or the environment "
            "(uv run + load_env)."
        )


@dataclass
class AppDeps:
    """Typical ``ctx.deps`` bag for SMB graphet apps."""

    settings: ExtSettings = field(default_factory=ExtSettings)
    db: SqliteHistoryStore | None = None
    kb: Any = None
    send: Any = None
    model: str | None = None
    tools: Any = None  # ToolRegistry optional

    def resolve_model(self, step: str = "default") -> str:
        from graphet_ext.runtime.models import ModelRouter, resolve_step_model

        router = ModelRouter.from_settings(self.settings)
        return resolve_step_model(self, step=step, router=router)


def build_app_deps(
    *,
    db_path: str | Path | None = None,
    kb_root: str | Path | None = None,
    send: Any = None,
    kb: Any = None,
    migrate_db: bool = True,
    settings: ExtSettings | None = None,
    load_dotenv: bool = True,
    open_kb: bool = False,
) -> AppDeps:
    """Construct :class:`AppDeps` with optional SQLite migrate and KB root.

    If *open_kb* is True, attach ``KnowledgeAgentFactory.from_kb_root`` when possible
    (requires ``pydantic-ai`` / valid packs); otherwise leave ``kb`` as None or use *kb*.
    """
    s = settings or load_settings(load_dotenv=load_dotenv)
    path = Path(db_path or s.db_path)
    db = SqliteHistoryStore(path)
    if migrate_db:
        db.migrate()

    kb_obj = kb
    if kb_obj is None and open_kb:
        root = Path(kb_root or s.kb_root)
        if root.is_dir():
            try:
                from graphet_ext.knowledge.agent import KnowledgeAgentFactory

                kb_obj = KnowledgeAgentFactory.from_kb_root(root, model=s.model)
            except Exception:
                kb_obj = None

    return AppDeps(
        settings=s,
        db=db,
        kb=kb_obj,
        send=send,
        model=s.model,
    )
