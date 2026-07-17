"""Runtime run_id helpers (no live graphet engine required)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from graphet_ext.history.sqlite import SqliteHistoryStore
from graphet_ext.runtime import last_run_id, link_interaction_run, run_id_from


@dataclass
class _FakeRun:
    run_id: str


class _FakeEngine:
    def __init__(self, run: object | None) -> None:
        self._last_run = run


class _FakeEnginePublic:
    def __init__(self, run: object | None) -> None:
        self.last_run = run


def test_run_id_from_str() -> None:
    assert run_id_from("  run_1  ") == "run_1"
    with pytest.raises(ValueError):
        run_id_from("   ")
    with pytest.raises(TypeError):
        run_id_from(123)


def test_run_id_from_object() -> None:
    assert run_id_from(_FakeRun("run_abc")) == "run_abc"


def test_last_run_id_public_and_private() -> None:
    assert last_run_id(_FakeEnginePublic(_FakeRun("pub"))) == "pub"
    assert last_run_id(_FakeEngine(_FakeRun("priv"))) == "priv"
    assert last_run_id(_FakeEngine(None)) is None
    assert last_run_id(object()) is None


def test_link_interaction_run(tmp_path: Path) -> None:
    store = SqliteHistoryStore(tmp_path / "h.db")
    store.migrate()
    iid, _ = store.get_or_create_inbound(
        email="a@b.com",
        external_id="m1",
        subject="hi",
    )
    rid = link_interaction_run(store, iid, _FakeRun("run_linked"))
    assert rid == "run_linked"
    item = store.get_by_run_id("run_linked")
    assert item is not None
    assert item.interaction_id == iid

    # str form
    link_interaction_run(store, iid, "run_linked_2")
    assert store.get_interaction(iid).run_id == "run_linked_2"  # type: ignore[union-attr]
