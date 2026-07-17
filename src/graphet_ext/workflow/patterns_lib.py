"""Code macros that emit graphet workflow dicts (Tier B).

Unlike ``patterns.py`` (LLM system prompt), this module builds concrete
``nodes`` / ``edges`` structures that pass ``WorkflowSpec`` validation.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any


def _step(fn: str, *, timeout: float | None = 60.0, retries: int = 0) -> dict[str, Any]:
    node: dict[str, Any] = {"type": "step", "function": fn}
    if timeout is not None:
        node["timeout"] = timeout
    if retries:
        node["retries"] = retries
    return node


def linear_pipeline(
    name: str,
    steps: list[str],
    *,
    state_model: str = "AppState",
    input_model: str | None = "AppInput",
    output_model: str | None = "AppResult",
    version: int = 1,
) -> dict[str, Any]:
    """A → B → C → finish-style linear graph."""
    if not steps:
        raise ValueError("steps must be non-empty")
    nodes = {s: _step(s) for s in steps}
    edges: list[dict[str, str]] = [{"from": "start", "to": steps[0]}]
    for a, b in zip(steps, steps[1:]):
        edges.append({"from": a, "to": b})
    edges.append({"from": steps[-1], "to": "end"})
    doc: dict[str, Any] = {
        "name": name,
        "version": version,
        "state_model": state_model,
        "nodes": nodes,
        "edges": edges,
    }
    if input_model:
        doc["input_model"] = input_model
    if output_model:
        doc["output_model"] = output_model
    return doc


def route_by_field(
    node_name: str,
    field: str,
    routes: dict[str, str],
    *,
    fallback: str | None = None,
    selector_prefix: str = "state",
) -> dict[str, Any]:
    """Fragment: single route node (merge into a full doc)."""
    node: dict[str, Any] = {
        "type": "route",
        "selector": f"{selector_prefix}.{field}",
        "routes": {str(k): str(v) for k, v in routes.items()},
    }
    if fallback:
        node["fallback"] = fallback
    return {"nodes": {node_name: node}, "edges": []}


def draft_critique_revise_node(
    name: str,
    *,
    draft: str = "draft",
    critique: str = "critique",
    revise: str = "revise",
    max_iters: int = 2,
    on_fail: str | None = None,
) -> dict[str, Any]:
    node: dict[str, Any] = {
        "type": "draft_critique_revise",
        "draft": draft,
        "critique": critique,
        "revise": revise,
        "max_iters": max_iters,
    }
    if on_fail:
        node["on_fail"] = on_fail
    return {"nodes": {name: node}, "edges": []}


def extract_validate_repair_node(
    name: str,
    *,
    extract: str = "extract",
    validate: str = "validate",
    repair: str = "repair",
    max_iters: int = 2,
    on_fail: str | None = None,
) -> dict[str, Any]:
    node: dict[str, Any] = {
        "type": "extract_validate_repair",
        "extract": extract,
        "validate": validate,
        "repair": repair,
        "max_iters": max_iters,
    }
    if on_fail:
        node["on_fail"] = on_fail
    return {"nodes": {name: node}, "edges": []}


def human_gate_node(
    name: str,
    approve_to: str,
    reject_to: str | None = None,
) -> dict[str, Any]:
    node: dict[str, Any] = {
        "type": "human_gate",
        "approve_to": approve_to,
    }
    if reject_to:
        node["reject_to"] = reject_to
    return {"nodes": {name: node}, "edges": []}


def fanout_join(
    spread_name: str,
    branches: dict[str, str],
    join_name: str,
    *,
    reducer: str = "reduce",
    policy: str = "all_required",
) -> dict[str, Any]:
    """spread + branch steps + join fragment."""
    nodes: dict[str, Any] = {
        spread_name: {
            "type": "spread",
            "branches": dict(branches),
            "join_to": join_name,
        },
        join_name: {
            "type": "join",
            "branches": list(branches.keys()),
            "reducer": reducer,
            "policy": policy,
        },
    }
    for _branch, start in branches.items():
        nodes[start] = _step(start)
    return {"nodes": nodes, "edges": []}


def review_then_publish(
    name: str = "review_publish",
    *,
    draft_fn: str = "draft",
    gate_name: str = "human_review",
    finish_fn: str = "finish",
    revise_fn: str = "revise_summary",
    state_model: str = "AppState",
    input_model: str = "AppInput",
    output_model: str = "AppResult",
) -> dict[str, Any]:
    """draft → human_gate → finish (reject loops via revise)."""
    nodes: dict[str, Any] = {
        draft_fn: _step(draft_fn, timeout=90.0, retries=1),
        gate_name: {
            "type": "human_gate",
            "approve_to": finish_fn,
            "reject_to": revise_fn,
        },
        revise_fn: _step(revise_fn, timeout=60.0),
        finish_fn: _step(finish_fn, timeout=15.0),
    }
    edges = [
        {"from": "start", "to": draft_fn},
        {"from": draft_fn, "to": gate_name},
        {"from": revise_fn, "to": gate_name},
        {"from": finish_fn, "to": "end"},
    ]
    return {
        "name": name,
        "version": 1,
        "state_model": state_model,
        "input_model": input_model,
        "output_model": output_model,
        "nodes": nodes,
        "edges": edges,
    }


def escalate_ladder(
    name: str = "escalate",
    *,
    cheap_fn: str = "cheap_pass",
    strong_fn: str = "strong_pass",
    route_name: str = "route_quality",
    field: str = "quality",
    finish_fn: str = "finish",
    gate_name: str = "human_escalation",
    state_model: str = "AppState",
    input_model: str = "AppInput",
    output_model: str = "AppResult",
) -> dict[str, Any]:
    """cheap → route(ok→finish, weak→strong) → strong → human_gate → finish."""
    nodes: dict[str, Any] = {
        cheap_fn: _step(cheap_fn, timeout=45.0),
        route_name: {
            "type": "route",
            "selector": f"state.{field}",
            "routes": {"ok": finish_fn, "weak": strong_fn},
            "fallback": strong_fn,
        },
        strong_fn: _step(strong_fn, timeout=90.0, retries=1),
        gate_name: {
            "type": "human_gate",
            "approve_to": finish_fn,
            "reject_to": finish_fn,
        },
        finish_fn: _step(finish_fn, timeout=15.0),
    }
    edges = [
        {"from": "start", "to": cheap_fn},
        {"from": cheap_fn, "to": route_name},
        {"from": strong_fn, "to": gate_name},
        {"from": finish_fn, "to": "end"},
    ]
    return {
        "name": name,
        "version": 1,
        "state_model": state_model,
        "input_model": input_model,
        "output_model": output_model,
        "nodes": nodes,
        "edges": edges,
    }


def merge_fragments(*fragments: dict[str, Any], base: dict[str, Any] | None = None) -> dict[str, Any]:
    """Merge node/edge fragments into one workflow dict."""
    out: dict[str, Any] = deepcopy(base) if base else {"nodes": {}, "edges": []}
    out.setdefault("nodes", {})
    out.setdefault("edges", [])
    for frag in fragments:
        for k, v in frag.items():
            if k == "nodes":
                overlap = set(out["nodes"]) & set(v)
                if overlap:
                    raise ValueError(f"node name collision: {sorted(overlap)}")
                out["nodes"].update(deepcopy(v))
            elif k == "edges":
                out["edges"].extend(deepcopy(v))
            elif k not in out or out[k] in (None, {}, []):
                out[k] = deepcopy(v)
    return out


def to_yaml(spec: dict[str, Any]) -> str:
    """Serialize workflow dict to YAML text."""
    import yaml

    return yaml.safe_dump(spec, sort_keys=False, default_flow_style=False, allow_unicode=True)


def route_then_polish(
    name: str = "route_polish",
    *,
    classify_fn: str = "classify",
    route_name: str = "route_by_priority",
    field: str = "priority",
    polish_name: str = "polish_reply",
    finish_fn: str = "finish",
    urgent_key: str = "urgent",
    normal_key: str = "normal",
    state_model: str = "AppState",
    input_model: str = "AppInput",
    output_model: str = "AppResult",
) -> dict[str, Any]:
    """classify → route(urgent→DCR, normal→finish)."""
    nodes: dict[str, Any] = {
        classify_fn: _step(classify_fn, timeout=45.0, retries=1),
        route_name: {
            "type": "route",
            "selector": f"state.{field}",
            "routes": {urgent_key: polish_name, normal_key: finish_fn},
            "fallback": finish_fn,
        },
        polish_name: {
            "type": "draft_critique_revise",
            "draft": "draft",
            "critique": "critique",
            "revise": "revise",
            "max_iters": 2,
            "on_fail": finish_fn,
        },
        finish_fn: _step(finish_fn, timeout=15.0),
    }
    edges = [
        {"from": "start", "to": classify_fn},
        {"from": classify_fn, "to": route_name},
        {"from": polish_name, "to": finish_fn},
        {"from": finish_fn, "to": "end"},
    ]
    return {
        "name": name,
        "version": 1,
        "state_model": state_model,
        "input_model": input_model,
        "output_model": output_model,
        "nodes": nodes,
        "edges": edges,
    }
