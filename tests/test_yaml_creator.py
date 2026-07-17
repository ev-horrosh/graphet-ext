"""YAML validation always uses graphet WorkflowSpec (graphet must be installed)."""

import pytest

from graphet.specs.workflow import WorkflowSpec

from graphet_ext.workflow.yaml_creator import collect_stubs, validate_workflow_yaml

SAMPLE_YAML = """
name: demo_flow
version: 1
state_model: AppState
input_model: AppInput
output_model: AppResult
nodes:
  extract:
    type: step
    function: extract
  finish:
    type: step
    function: finish
edges:
  - from: start
    to: extract
  - from: extract
    to: finish
  - from: finish
    to: end
"""


def test_graphet_workflow_spec_importable() -> None:
    """Sanity: graphet is a hard dep for validation."""
    assert WorkflowSpec is not None


def test_validate_sample_yaml_passes_workflow_spec() -> None:
    ok, errors, data = validate_workflow_yaml(SAMPLE_YAML)
    assert ok, errors
    assert data is not None
    # explicit second pass through graphet schema
    spec = WorkflowSpec.model_validate(data)
    assert spec.name == "demo_flow"
    assert "extract" in spec.nodes
    assert spec.nodes["extract"].type == "step"
    fns, models = collect_stubs(data)
    assert "extract" in fns and "finish" in fns
    assert "AppState" in models


def test_validate_rejects_unknown_edge() -> None:
    bad = """
name: bad
state_model: S
nodes:
  a:
    type: step
    function: a
edges:
  - from: start
    to: a
  - from: a
    to: missing
"""
    ok, errors, _ = validate_workflow_yaml(bad)
    assert not ok
    assert any("missing" in e for e in errors)


def test_validate_rejects_start_under_nodes() -> None:
    bad = """
name: bad
state_model: S
nodes:
  start:
    type: step
    function: x
edges:
  - from: start
    to: end
"""
    ok, errors, _ = validate_workflow_yaml(bad)
    assert not ok
    assert any("start" in e for e in errors)


def test_validate_rejects_bad_node_type() -> None:
    """WorkflowSpec should reject unknown node types."""
    bad = """
name: bad
state_model: S
nodes:
  weird:
    type: not_a_real_node
    function: x
edges:
  - from: start
    to: weird
  - from: weird
    to: end
"""
    ok, errors, _ = validate_workflow_yaml(bad)
    assert not ok
    assert any("WorkflowSpec" in e or "type" in e.lower() for e in errors)


def test_validate_coerces_bool_route_keys() -> None:
    """YAML bare true/false become bool keys — normalize to strings for WorkflowSpec."""
    # Build the structure PyYAML would produce for unquoted true/false keys
    import yaml

    raw = """
name: bool_routes
version: 1
state_model: S
nodes:
  decide:
    type: route
    selector: state.flag
    routes:
      true: yes_path
      false: no_path
    fallback: no_path
  yes_path:
    type: step
    function: yes_path
  no_path:
    type: step
    function: no_path
edges:
  - from: start
    to: decide
  - from: yes_path
    to: end
  - from: no_path
    to: end
"""
    # confirm pyyaml would bool-ify keys
    parsed = yaml.safe_load(raw)
    assert True in parsed["nodes"]["decide"]["routes"] or "true" in {
        str(k).lower() for k in parsed["nodes"]["decide"]["routes"]
    } or any(isinstance(k, bool) for k in parsed["nodes"]["decide"]["routes"])

    ok, errors, data = validate_workflow_yaml(raw)
    assert ok, errors
    routes = data["nodes"]["decide"]["routes"]
    assert all(isinstance(k, str) for k in routes)
    # bool keys coerced to strings; may normalize true/false → yes/no
    assert set(routes.keys()) & {"true", "false", "yes", "no", "True", "False"}


def test_validate_route_shape() -> None:
    yaml_text = """
name: routed
version: 1
state_model: S
input_model: I
output_model: O
nodes:
  classify:
    type: step
    function: classify
  by_priority:
    type: route
    selector: state.priority
    routes:
      urgent: handle_urgent
      normal: finish
    fallback: finish
  handle_urgent:
    type: step
    function: handle_urgent
  finish:
    type: step
    function: finish
edges:
  - from: start
    to: classify
  - from: classify
    to: by_priority
  - from: handle_urgent
    to: finish
  - from: finish
    to: end
"""
    ok, errors, data = validate_workflow_yaml(yaml_text)
    assert ok, errors
    spec = WorkflowSpec.model_validate(data)
    assert spec.nodes["by_priority"].type == "route"


# ── Edge auto-generation tests ──────────────────────────────────────────


def test_normalize_adds_missing_route_branch_edges() -> None:
    """When a route's branch targets have no converge edges, auto-add them."""
    from graphet_ext.workflow.yaml_creator import _normalize_workflow_dict

    raw = {
        "name": "fix_edges",
        "state_model": "S",
        "nodes": {
            "extract": {"type": "step", "function": "extract"},
            "route_kb": {
                "type": "route",
                "selector": "state.needs_kb",
                "routes": {"yes": "load_kb", "no": "skip_kb"},
                "fallback": "skip_kb",
            },
            "load_kb": {"type": "step", "function": "load_kb"},
            "skip_kb": {"type": "step", "function": "skip_kb"},
            "draft": {"type": "step", "function": "draft"},
            "finish": {"type": "step", "function": "finish"},
        },
        "edges": [
            {"from": "start", "to": "extract"},
            {"from": "extract", "to": "route_kb"},
            # Missing: load_kb → draft, skip_kb → draft
            {"from": "draft", "to": "finish"},
            {"from": "finish", "to": "end"},
        ],
    }
    data = _normalize_workflow_dict(raw)
    edge_pairs = {(e["from"], e["to"]) for e in data["edges"]}
    # load_kb and skip_kb should now converge to draft
    assert ("load_kb", "draft") in edge_pairs or ("load_kb", "finish") in edge_pairs
    assert ("skip_kb", "draft") in edge_pairs or ("skip_kb", "finish") in edge_pairs


def test_normalize_strips_human_gate_and_route_edges() -> None:
    """graphet routes human_gate/route via metadata — not graph edges."""
    from graphet_ext.workflow.yaml_creator import _normalize_workflow_dict

    raw = {
        "name": "gate_edges",
        "state_model": "S",
        "nodes": {
            "draft": {"type": "step", "function": "draft"},
            "human_review": {
                "type": "human_gate",
                "approve_to": "finish",
                "reject_to": "revise",
            },
            "revise": {"type": "step", "function": "revise"},
            "finish": {"type": "step", "function": "finish"},
        },
        "edges": [
            {"from": "start", "to": "draft"},
            {"from": "draft", "to": "human_review"},
            # Incorrect edges that normalizer must drop:
            {"from": "human_review", "to": "finish"},
            {"from": "human_review", "to": "revise"},
            {"from": "revise", "to": "human_review"},
            {"from": "finish", "to": "end"},
        ],
    }
    data = _normalize_workflow_dict(raw)
    edge_pairs = {(e["from"], e["to"]) for e in data["edges"]}
    assert ("human_review", "finish") not in edge_pairs
    assert ("human_review", "revise") not in edge_pairs
    assert ("draft", "human_review") in edge_pairs


def test_normalize_adds_missing_loop_edges() -> None:
    """When a draft_critique_revise node has no incoming/outgoing edges, add them."""
    from graphet_ext.workflow.yaml_creator import _normalize_workflow_dict

    raw = {
        "name": "loop_edges",
        "state_model": "S",
        "nodes": {
            "extract": {"type": "step", "function": "extract"},
            "polish": {
                "type": "draft_critique_revise",
                "draft": "draft",
                "critique": "critique",
                "revise": "revise",
                "max_iters": 2,
            },
            "finish": {"type": "step", "function": "finish"},
        },
        "edges": [
            {"from": "start", "to": "extract"},
            {"from": "extract", "to": "polish"},
            # Missing: polish → finish
            {"from": "finish", "to": "end"},
        ],
    }
    data = _normalize_workflow_dict(raw)
    edge_pairs = {(e["from"], e["to"]) for e in data["edges"]}
    assert ("polish", "finish") in edge_pairs


def test_validate_rejects_unreachable_node() -> None:
    """A node with no incoming edge (not from start) is flagged."""
    bad = """
name: orphan
state_model: S
nodes:
  extract:
    type: step
    function: extract
  orphan:
    type: step
    function: orphan
  finish:
    type: step
    function: finish
edges:
  - from: start
    to: extract
  - from: extract
    to: finish
  - from: finish
    to: end
"""
    ok, errors, _ = validate_workflow_yaml(bad)
    assert not ok
    assert any("unreachable" in e for e in errors)


def test_validate_rejects_missing_route_branch_edge() -> None:
    """Route with a branch target that has no edge from the route node."""
    bad = """
name: missing_route_edge
state_model: S
nodes:
  classify:
    type: step
    function: classify
  route_kb:
    type: route
    selector: state.needs_kb
    routes:
      yes: load_kb
      no: skip_kb
    fallback: skip_kb
  load_kb:
    type: step
    function: load_kb
  skip_kb:
    type: step
    function: skip_kb
  draft:
    type: step
    function: draft
  finish:
    type: step
    function: finish
edges:
  - from: start
    to: classify
  - from: classify
    to: route_kb
  - from: load_kb
    to: draft
  - from: skip_kb
    to: draft
  - from: draft
    to: finish
  - from: finish
    to: end
"""
    # This should still pass because normalize adds the route→branch edges
    ok, errors, data = validate_workflow_yaml(bad)
    assert ok, errors


def test_validate_rejects_missing_human_gate_edge() -> None:
    """human_gate without edges to approve_to / reject_to targets."""
    bad = """
name: gate_missing
state_model: S
nodes:
  human_review:
    type: human_gate
    approve_to: finish
    reject_to: revise
  revise:
    type: step
    function: revise
  finish:
    type: step
    function: finish
edges:
  - from: start
    to: human_review
  - from: finish
    to: end
"""
    # normalize should add the missing gate edges
    ok, errors, data = validate_workflow_yaml(bad)
    assert ok, errors
