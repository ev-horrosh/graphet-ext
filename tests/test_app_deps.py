"""AppDeps / settings."""

from __future__ import annotations

from pathlib import Path

import pytest

from graphet_ext.runtime.deps import (
    AppDeps,
    build_app_deps,
    load_settings,
    require_openai_key,
)


def test_load_settings_env() -> None:
    s = load_settings(
        env={
            "GRAPHET_YAML_MODEL": "openai:gpt-test",
            "GRAPHET_STRONG_MODEL": "openai:gpt-strong",
            "GRAPHET_KB_ROOT": "mykb",
            "GRAPHET_DB_PATH": "data/x.db",
        },
        load_dotenv=False,
    )
    assert s.model == "openai:gpt-test"
    assert s.strong_model == "openai:gpt-strong"
    assert s.kb_root == "mykb"
    assert s.db_path == "data/x.db"


def test_require_openai_key() -> None:
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        require_openai_key(env={})
    require_openai_key(env={"OPENAI_API_KEY": "sk-test"})


def test_build_app_deps(tmp_path: Path) -> None:
    db = tmp_path / "app.db"
    deps = build_app_deps(db_path=db, migrate_db=True, load_dotenv=False, open_kb=False)
    assert isinstance(deps, AppDeps)
    assert deps.db is not None
    assert db.is_file()
    assert deps.settings.model
