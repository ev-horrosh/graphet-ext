"""Scaffold compile-verify loop helpers."""

from __future__ import annotations

from graphet_ext.workflow.patterns_lib import linear_pipeline, to_yaml
from graphet_ext.workflow.scaffold_verify_loop import (
    merge_verify_into_issues,
    should_revise,
    verify_workflow_yaml,
)


def test_verify_good_yaml() -> None:
    text = to_yaml(linear_pipeline("ok", ["a", "finish"]))
    assert verify_workflow_yaml(text) == []


def test_verify_bad_yaml() -> None:
    errs = verify_workflow_yaml("not: a: workflow")
    assert errs


def test_merge_and_should_revise() -> None:
    issues = merge_verify_into_issues(["[error] x"], "bad {{{")
    assert any("[compile]" in i for i in issues)
    assert should_revise(issues, generation_count=1, max_generations=2) is True
    assert should_revise(issues, generation_count=2, max_generations=2) is False
    assert should_revise([], generation_count=0) is False
