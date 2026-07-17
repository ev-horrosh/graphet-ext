"""NL → graphet workflow.yaml (YAML only; scaffold is separate).

Scope: produce a **valid** graphet graph from a brief.
Does not implement steps, OKF, or agents — only the YAML blueprint.

    Agent("openai:gpt-5.4-nano", output_type=YamlOut, ...)

Needs OPENAI_API_KEY. Override: GRAPHET_YAML_MODEL.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from graphet_ext.workflow.patterns import yaml_author_system_prompt

DEFAULT_MODEL = os.environ.get("GRAPHET_YAML_MODEL", "openai:gpt-5.4-nano")

# Full independent instructions (knowledge is the system prompt body).
_INSTRUCTIONS = f"""\
{yaml_author_system_prompt()}

## Task format for each request

1. Fill steps_outline with 3–8 short snake_case step or node names from the brief.
2. Fill workflow_yaml with one complete document that follows the rules above.
   First line of workflow_yaml must be: name: ...
   No markdown fences, no wrapper key around the document.
"""


class YamlOut(BaseModel):
    """Plan steps first, then emit YAML (helps small models)."""

    steps_outline: list[str] = Field(
        description="Ordered short snake_case step names extracted from the brief (3–8 items)"
    )
    workflow_yaml: str = Field(
        description="Root graphet workflow.yaml starting with name: (no wrapper, no fences)"
    )
    notes: str = ""


@dataclass
class YamlCreateResult:
    yaml_text: str
    name: str | None = None
    valid: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    steps_outline: list[str] = field(default_factory=list)
    model: str | None = None


def _yaml_text(raw: str) -> str:
    return _strip_fences(raw, lang="yaml|yml")


def _edge_set(edges: list[dict[str, str]]) -> set[tuple[str, str]]:
    return {(e["from"], e["to"]) for e in edges if isinstance(e, dict) and e.get("from") and e.get("to")}



def _find_converge_target(
    nodes: dict[str, Any],
    branch_targets: set[str],
    edges: list[dict[str, str]],
    *,
    node_order: list[str],
) -> str | None:
    """Find where branch paths converge — the shared next node after all branches.

    Strategy: find the node in node_order that appears AFTER the route node
    and is NOT itself a branch target. This is the spine continuation.
    For single branches, the converge is the next spine node after the branch subtree.
    For multiple branches, it's the first spine node not in branch_targets.
    """
    if not branch_targets:
        return None

    # The converge target is the next spine node that is not a branch target.
    # Walk node_order and find the first node after any branch target that isn't
    # itself a branch target.
    seen_branch = False
    for n in node_order:
        if n in branch_targets:
            seen_branch = True
            continue
        if seen_branch and n not in branch_targets:
            return n

    # Fallback: look for a node that has edges FROM multiple branch targets
    edge_from_map: dict[str, list[str]] = {}
    for e in edges:
        if isinstance(e, dict) and e.get("from") and e.get("to"):
            edge_from_map.setdefault(e["to"], []).append(e["from"])
    for target, sources in edge_from_map.items():
        if target in branch_targets:
            continue
        if len(set(sources) & branch_targets) >= 1 and target in nodes:
            return target

    return None


def _normalize_workflow_dict(data: dict[str, Any]) -> dict[str, Any]:
    if not ("name" in data and "nodes" in data):
        if len(data) == 1:
            inner = next(iter(data.values()))
            if isinstance(inner, dict) and ("name" in inner or "nodes" in inner):
                data = inner
        else:
            for key in ("workflow", "spec", "workflow_yaml", "yaml"):
                inner = data.get(key)
                if isinstance(inner, dict) and ("name" in inner or "nodes" in inner):
                    data = inner
                    break

    data = dict(data)
    if data.get("deps_model") is not None and not isinstance(data.get("deps_model"), str):
        data.pop("deps_model", None)
    for key in ("input_model", "output_model", "state_model"):
        if data.get(key) is not None and not isinstance(data.get(key), str):
            data.pop(key, None)

    nodes = data.get("nodes") if isinstance(data.get("nodes"), dict) else {}
    if isinstance(nodes, dict):
        for _n, spec in nodes.items():
            if not isinstance(spec, dict) or spec.get("type") != "route":
                continue
            routes = spec.get("routes")
            if not isinstance(routes, dict):
                continue
            fixed: dict[str, str] = {}
            for rk, rv in routes.items():
                sk = ("true" if rk else "false") if isinstance(rk, bool) else str(rk)
                # normalize yes/no style
                if sk.lower() in ("true", "yes", "y", "1"):
                    sk = "yes" if sk.lower() in ("yes", "y", "true", "1") else sk
                if sk.lower() in ("false", "no", "n", "0"):
                    sk = "no" if sk.lower() in ("no", "n", "false", "0") else sk
                fixed[sk] = str(rv)
            spec["routes"] = fixed
            if spec.get("fallback") is not None:
                spec["fallback"] = str(spec["fallback"])
            if spec.get("selector") is not None:
                spec["selector"] = str(spec["selector"])

    edges: list[dict[str, str]] = list(
        data.get("edges") if isinstance(data.get("edges"), list) else []
    )
    if nodes:
        # Drop edges that must NOT exist as graph edges in graphet:
        # - from route nodes (destinations live in routes:)
        # - from human_gate nodes (destinations live in approve_to/reject_to)
        route_names = {
            n
            for n, s in nodes.items()
            if isinstance(s, dict) and s.get("type") == "route"
        }
        gate_names = {
            n
            for n, s in nodes.items()
            if isinstance(s, dict) and s.get("type") == "human_gate"
        }
        edges = [
            e
            for e in edges
            if isinstance(e, dict)
            and e.get("from") not in route_names
            and e.get("from") not in gate_names
        ]
        # Dedupe edges
        seen_e: set[tuple[str, str]] = set()
        deduped: list[dict[str, str]] = []
        for e in edges:
            key = (str(e.get("from")), str(e.get("to")))
            if key in seen_e or not key[0] or not key[1]:
                continue
            seen_e.add(key)
            deduped.append({"from": key[0], "to": key[1]})
        edges = deduped
        es = _edge_set(edges)
        node_order = list(nodes.keys())

        # 1. Ensure start → entry (first node with no incoming, else first key)
        if not any(isinstance(e, dict) and e.get("from") == "start" for e in edges):
            entry = next(iter(nodes.keys()))
            edges = [{"from": "start", "to": entry}, *edges]
            es = _edge_set(edges)

        # 2. Route branch *targets* only: if a branch start has no outgoing edge,
        #    wire it to a converge node when unambiguous. Never edge from the route node.
        for nname, spec in nodes.items():
            if not isinstance(spec, dict) or spec.get("type") != "route":
                continue
            routes = spec.get("routes") if isinstance(spec.get("routes"), dict) else {}
            fallback = str(spec.get("fallback") or "")
            branch_targets = {str(v) for v in routes.values()}
            if fallback:
                branch_targets.add(fallback)

            converge = _find_converge_target(
                nodes, branch_targets, edges, node_order=node_order
            )
            for bt in branch_targets:
                if bt not in nodes or bt == "end":
                    continue
                has_outgoing = any(
                    isinstance(e, dict) and e.get("from") == bt for e in edges
                )
                if has_outgoing:
                    continue
                if converge and converge in nodes and converge != bt:
                    edges.append({"from": bt, "to": converge})
                    es.add((bt, converge))
                else:
                    edges.append({"from": bt, "to": "end"})
                    es.add((bt, "end"))

        # 3. human_gate: do not add graph edges (approve_to / reject_to own routing)

        # 4. Loop / complex nodes: ensure single in/out spine edge if missing
        for nname, spec in nodes.items():
            if not isinstance(spec, dict):
                continue
            if spec.get("type") in (
                "draft_critique_revise",
                "extract_validate_repair",
                "sequential_loop",
                "orchestrator_worker",
            ):
                has_incoming = any(
                    isinstance(e, dict) and e.get("to") == nname for e in edges
                )
                if not has_incoming:
                    idx = node_order.index(nname) if nname in node_order else -1
                    if idx > 0:
                        prev = node_order[idx - 1]
                        if prev not in route_names and (prev, nname) not in es:
                            edges.append({"from": prev, "to": nname})
                            es.add((prev, nname))
                has_outgoing = any(
                    isinstance(e, dict) and e.get("from") == nname for e in edges
                )
                if not has_outgoing:
                    idx = node_order.index(nname) if nname in node_order else -1
                    if idx >= 0 and idx < len(node_order) - 1:
                        nxt = node_order[idx + 1]
                        if (nname, nxt) not in es:
                            edges.append({"from": nname, "to": nxt})
                            es.add((nname, nxt))
                    elif (nname, "end") not in es:
                        edges.append({"from": nname, "to": "end"})
                        es.add((nname, "end"))

        # 5. Ensure at least one path to end
        if not any(isinstance(e, dict) and e.get("to") == "end" for e in edges):
            last = node_order[-1]
            if last not in route_names and last not in gate_names:
                edges.append({"from": last, "to": "end"})

        data["edges"] = edges

    return data


def _dict_to_yaml(data: dict[str, Any]) -> str:
    import yaml

    return yaml.safe_dump(
        data, sort_keys=False, default_flow_style=False, allow_unicode=True
    )


def validate_workflow_yaml(
    yaml_text: str,
) -> tuple[bool, list[str], dict[str, Any] | None]:
    """Validate with graphet WorkflowSpec (graphet required)."""
    from graphet.specs.workflow import WorkflowSpec

    errors: list[str] = []
    try:
        import yaml

        data = yaml.safe_load(yaml_text)
    except Exception as exc:
        return False, [str(exc)], None
    if not isinstance(data, dict):
        return False, ["root must be a mapping"], None

    data = _normalize_workflow_dict(data)

    for key in ("name", "state_model", "nodes", "edges"):
        if key not in data:
            errors.append(f"missing {key}")
    nodes = data.get("nodes") if isinstance(data.get("nodes"), dict) else {}
    if not nodes:
        errors.append("nodes empty")
    if "start" in nodes or "end" in nodes:
        errors.append("do not declare start/end under nodes")
    for i, e in enumerate(data.get("edges") or []):
        if not isinstance(e, dict) or not e.get("from") or not e.get("to"):
            errors.append(f"edges[{i}] bad")
            continue
        for end, lab in ((e["from"], "from"), (e["to"], "to")):
            if end not in ("start", "end") and end not in nodes:
                errors.append(f"edges[{i}].{lab} unknown: {end}")

    try:
        # Strip scaffold metadata before graphet validation (it's for codegen only)
        spec_data = {k: v for k, v in data.items() if k != "scaffold"}
        WorkflowSpec.model_validate(spec_data)
    except Exception as exc:
        errors.append(f"WorkflowSpec: {exc}")

    # ── Edge completeness checks (graphet-correct) ──────────────────────
    # Route destinations live in routes:/fallback — NOT as edges from the route.
    # Human gate destinations live in approve_to/reject_to — NOT as edges.
    nodes = data.get("nodes") if isinstance(data.get("nodes"), dict) else {}
    edge_list = data.get("edges") if isinstance(data.get("edges"), list) else []
    all_nodes = set(nodes.keys())

    # Nodes entered via route / human_gate / spread branch starts
    soft_entry: set[str] = set()
    for nname, spec in nodes.items():
        if not isinstance(spec, dict):
            continue
        t = spec.get("type")
        if t == "route":
            routes = spec.get("routes") if isinstance(spec.get("routes"), dict) else {}
            for rk, target in routes.items():
                target = str(target)
                if target and target not in all_nodes and target != "end":
                    errors.append(
                        f"route '{nname}' target '{rk}' → '{target}' is not a node"
                    )
                elif target in all_nodes:
                    soft_entry.add(target)
            fb = str(spec.get("fallback") or "")
            if fb and fb not in all_nodes and fb != "end":
                errors.append(f"route '{nname}' fallback '{fb}' is not a node")
            elif fb in all_nodes:
                soft_entry.add(fb)
        elif t == "human_gate":
            for label in ("approve_to", "reject_to"):
                target = str(spec.get(label) or "")
                if not target:
                    continue
                if target not in all_nodes and target != "end":
                    errors.append(
                        f"human_gate '{nname}' {label} '{target}' is not a node"
                    )
                elif target in all_nodes:
                    soft_entry.add(target)
        elif t == "spread":
            branches = spec.get("branches") if isinstance(spec.get("branches"), dict) else {}
            for _b, start in branches.items():
                if start in all_nodes:
                    soft_entry.add(str(start))

    nodes_with_incoming: set[str] = set(soft_entry)
    for e in edge_list:
        if not isinstance(e, dict) or not e.get("from") or not e.get("to"):
            continue
        if e["to"] in all_nodes:
            nodes_with_incoming.add(str(e["to"]))
        if e.get("from") == "start" and e["to"] in all_nodes:
            nodes_with_incoming.add(str(e["to"]))

    special_types = {"spread", "join"}
    for nname, spec in nodes.items():
        if not isinstance(spec, dict) or spec.get("type") in special_types:
            continue
        if nname not in nodes_with_incoming:
            errors.append(f"node '{nname}' is unreachable (no incoming edge or route/gate entry)")

    return not errors, errors, data


def collect_stubs(data: dict[str, Any] | None) -> tuple[list[str], list[str]]:
    if not data:
        return [], []
    models = [
        str(data[k])
        for k in ("state_model", "input_model", "output_model", "deps_model")
        if data.get(k)
    ]
    fns: set[str] = set()
    for spec in (data.get("nodes") or {}).values():
        if not isinstance(spec, dict):
            continue
        t = spec.get("type")
        keys = {
            "step": ("function",),
            "draft_critique_revise": ("draft", "critique", "revise"),
            "extract_validate_repair": ("extract", "validate", "repair"),
            "join": ("reducer",),
        }.get(t, ())
        for k in keys:
            if spec.get(k):
                fns.add(str(spec[k]))
    return sorted(fns), models


def route_selector_fields(data: dict[str, Any] | None) -> list[str]:
    """state.foo → foo for simple selectors (for stub state fields)."""
    if not data:
        return []
    fields: list[str] = []
    for spec in (data.get("nodes") or {}).values():
        if not isinstance(spec, dict) or spec.get("type") != "route":
            continue
        sel = str(spec.get("selector") or "")
        m = re.match(r"^state\.([a-zA-Z_][a-zA-Z0-9_]*)$", sel)
        if m:
            fields.append(m.group(1))
    return sorted(set(fields))


def classify_fn(name: str) -> str:
    """Classify a workflow function name.

    Returns one of: ``"bool"``, ``"finish"``, ``"noop"``, ``"knowledge"``, ``"agent"``.

    ``knowledge`` steps are wired to :class:`~graphet_ext.knowledge.agent.KnowledgeAgentFactory`
    (map→choose→get) — domain-neutral, not email-only.
    """
    low = name.lower()
    if "critique" in low or low == "validate" or low.endswith("_validate") or low.startswith("validate_"):
        return "bool"
    if low in ("finish", "finalize") or "finalize" in low or low.endswith("_finish"):
        return "finish"
    # Explicit no-ops (must check before knowledge — skip_kb is not a KB load)
    if (
        low.startswith("skip_")
        or low.startswith("set_")
        or low in ("skip_kb", "skip_calc", "noop", "pass")
    ):
        return "noop"
    # Knowledge retrieval / enrichment (any domain pack under kb/)
    if _is_knowledge_name(low):
        return "knowledge"
    return "agent"


def _is_knowledge_name(low: str) -> bool:
    """True for step names that should use KnowledgeAgentFactory."""
    if low.startswith("skip_"):
        return False
    needles = (
        "knowledge",
        "load_kb",
        "loadkb",
        "fetch_kb",
        "fetchkb",
        "enrich_kb",
        "kb_enrich",
        "retrieve_kb",
        "lookup_kb",
        "kb_lookup",
        "kb_load",
        "kb_fetch",
    )
    return any(n in low for n in needles)


def derive_state_fields(
    data: dict[str, Any],
    fns: list[str] | None = None,
) -> list[str]:
    """Derive state fields from scaffold section, route selectors, or function patterns."""
    scaffold = data.get("scaffold") if isinstance(data.get("scaffold"), dict) else None
    if scaffold and scaffold.get("state_fields"):
        return list(scaffold["state_fields"].keys())

    route_fields = route_selector_fields(data)
    extra = list(route_fields)

    if fns:
        for fn in fns:
            low = fn.lower()
            if ("load_kb" in low or "knowledge" in low) and "kb_context" not in extra:
                extra.append("kb_context")
            if ("calculat" in low or "calc" in low) and "calc_result" not in extra:
                extra.append("calc_result")
    if "intent" not in extra:
        extra.append("intent")

    return extra


def _strip_fences(raw: str, lang: str = "") -> str:
    """Strip markdown code fences from LLM output."""
    raw = raw.strip()
    pattern = rf"```(?:{lang})?\s*\n(.*?)```" if lang else r"```\w*\s*\n(.*?)```"
    m = re.search(pattern, raw, re.DOTALL | re.I)
    if m:
        raw = m.group(1).strip()
    return raw + ("\n" if not raw.endswith("\n") else "")


@lru_cache(maxsize=8)
def yaml_author_agent(model: str = DEFAULT_MODEL):
    from pydantic_ai import Agent

    return Agent(model, output_type=YamlOut, system_prompt=_INSTRUCTIONS)


class YamlWorkflowAuthor:
    """Brief → validated graphet workflow YAML only."""

    def __init__(self, *, model: str | None = None) -> None:
        self.model = model or DEFAULT_MODEL

    async def create(self, brief: str, *, name: str | None = None) -> YamlCreateResult:
        prompt = (
            f"Brief:\n{brief.strip()}\n\n"
            f"Suggested workflow name: {name or '(pick short snake_case)'}\n\n"
            "1) Fill steps_outline with 3–8 simple steps from the brief.\n"
            "2) Fill workflow_yaml as a root document (start with name:).\n"
            "Keep it simple. Prefer steps over complex graphs.\n"
        )
        out = (await yaml_author_agent(self.model).run(prompt)).output
        text = _yaml_text(out.workflow_yaml)
        ok, errors, data = validate_workflow_yaml(text)
        if data is not None:
            try:
                text = _dict_to_yaml(data)
            except Exception:
                pass
        warnings = []
        if out.notes:
            warnings.append(out.notes)
        if out.steps_outline:
            warnings.append("steps_outline: " + " → ".join(out.steps_outline))
        return YamlCreateResult(
            yaml_text=text,
            name=(data or {}).get("name") if data else name,
            valid=ok,
            errors=errors,
            warnings=warnings,
            steps_outline=list(out.steps_outline or []),
            model=self.model,
        )

    def write(
        self, result: YamlCreateResult, path: str | Path, *, only_if_valid: bool = True
    ) -> Path:
        if only_if_valid and not result.valid:
            raise ValueError("invalid YAML: " + "; ".join(result.errors))
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(result.yaml_text, encoding="utf-8")
        return p
