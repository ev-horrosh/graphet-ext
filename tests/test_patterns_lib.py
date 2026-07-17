"""Pattern library macros → WorkflowSpec."""

from __future__ import annotations

from graphet_ext.workflow import patterns_lib as pl
from graphet_ext.workflow.verify import compile_generated_yaml
from graphet_ext.workflow.yaml_creator import validate_workflow_yaml


def test_linear_pipeline_validates() -> None:
    doc = pl.linear_pipeline("lin", ["extract", "classify", "finish"])
    text = pl.to_yaml(doc)
    ok, errors, _ = validate_workflow_yaml(text)
    assert ok, errors
    vr = compile_generated_yaml(text)
    assert vr.ok, vr.errors


def test_route_then_polish() -> None:
    doc = pl.route_then_polish("rp")
    ok, errors, _ = validate_workflow_yaml(pl.to_yaml(doc))
    assert ok, errors
    assert doc["nodes"]["polish_reply"]["type"] == "draft_critique_revise"


def test_fanout_join_fragment_merge() -> None:
    base = pl.linear_pipeline("fan", ["prepare", "finish"])
    # replace middle with fanout — simpler: full custom
    frag = pl.fanout_join(
        "fan_out",
        {"a": "branch_a", "b": "branch_b"},
        "fan_in",
        reducer="reduce_signals",
    )
    assert "fan_out" in frag["nodes"]
    assert frag["nodes"]["fan_in"]["type"] == "join"


def test_escalate_ladder_has_gate() -> None:
    doc = pl.escalate_ladder("esc")
    assert doc["nodes"]["human_escalation"]["type"] == "human_gate"
    ok, errors, _ = validate_workflow_yaml(pl.to_yaml(doc))
    assert ok, errors
    vr = compile_generated_yaml(pl.to_yaml(doc))
    assert vr.ok, vr.errors


def test_review_then_publish() -> None:
    doc = pl.review_then_publish("rtp")
    ok, errors, _ = validate_workflow_yaml(pl.to_yaml(doc))
    assert ok, errors


def test_merge_collision() -> None:
    a = {"nodes": {"x": {"type": "step", "function": "x"}}, "edges": []}
    b = {"nodes": {"x": {"type": "step", "function": "y"}}, "edges": []}
    try:
        pl.merge_fragments(a, b)
        assert False, "expected collision"
    except ValueError as e:
        assert "collision" in str(e)
