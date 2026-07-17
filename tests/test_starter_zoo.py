"""Starter zoo: YAML compile + package imports (no live LLM)."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from graphet_ext.workflow.verify import compile_generated_yaml
from graphet_ext.workflow.yaml_creator import validate_workflow_yaml

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "agents"

STARTERS = [
    "email_edge_flow",
    "lead_quote",
    "doc_request",
    "support_escalate",
    "booking_request",
    "chat_kb",
]


@pytest.mark.parametrize("name", STARTERS)
def test_starter_yaml_compiles(name: str) -> None:
    path = AGENTS / f"{name}.yaml"
    assert path.is_file(), f"missing {path}"
    text = path.read_text(encoding="utf-8")
    ok, errors, _ = validate_workflow_yaml(text)
    assert ok, errors
    vr = compile_generated_yaml(text)
    assert vr.ok, vr.errors


@pytest.mark.parametrize(
    "pkg,finish_name",
    [
        ("lead_quote", "lead_finish"),
        ("doc_request", "doc_finish"),
        ("support_escalate", "esc_finish"),
        ("booking_request", "book_finish"),
        ("chat_kb", "chat_finish"),
    ],
)
def test_starter_package_imports(pkg: str, finish_name: str) -> None:
    import sys

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    mod = importlib.import_module(f"agents.{pkg}.functions")
    assert hasattr(mod, finish_name)


def test_kb_starters_exist() -> None:
    assert (ROOT / "kb" / "starters" / "hours" / "business-hours.md").is_file()
    assert (ROOT / "kb" / "starters" / "pricing" / "labor-rates.md").is_file()
    assert (ROOT / "kb" / "starters" / "policy" / "common-requests.md").is_file()


def test_agents_readme_lists_starters() -> None:
    readme = (AGENTS / "README.md").read_text(encoding="utf-8")
    for name in STARTERS:
        assert name in readme
