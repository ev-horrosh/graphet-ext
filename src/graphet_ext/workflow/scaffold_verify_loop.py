"""Compile-verify helpers for scaffold output (Tier B6)."""

from __future__ import annotations

from typing import Any

from graphet_ext.workflow.verify import VerifyResult, compile_generated_yaml


def verify_workflow_yaml(yaml_text: str) -> list[str]:
    """Return compile/validate error strings (empty if ok)."""
    if not (yaml_text or "").strip():
        return ["empty workflow_yaml"]
    result = compile_generated_yaml(yaml_text)
    if result.ok:
        return []
    return list(result.errors or ["compile failed"])


def verify_and_flag(yaml_text: str) -> VerifyResult:
    """Full :class:`VerifyResult` for generated YAML."""
    return compile_generated_yaml(yaml_text or "")


def should_revise(
    issues: list[str],
    *,
    generation_count: int,
    max_generations: int = 2,
) -> bool:
    """Whether scaffold pipeline should loop generate_code again."""
    if not issues:
        return False
    return generation_count < max_generations


def merge_verify_into_issues(
    issues: list[str],
    yaml_text: str,
) -> list[str]:
    """Append compile errors (prefixed) to existing review issues."""
    out = list(issues)
    for err in verify_workflow_yaml(yaml_text):
        tagged = f"[compile] {err}"
        if tagged not in out:
            out.append(tagged)
    return out
