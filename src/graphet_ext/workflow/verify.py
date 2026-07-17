"""Compile-check generated graphet workflow YAML.

Registers ephemeral stub models/functions so ``WorkflowCompiler`` can build
the graph without real step implementations.
"""

from __future__ import annotations

from dataclasses import dataclass, field, make_dataclass
from typing import Any

from graphet import WorkflowCompiler
from graphet.registry.functions import FunctionRegistry
from graphet.registry.states import StateRegistry

from graphet_ext.workflow.yaml_creator import (
    classify_fn,
    collect_stubs,
    derive_state_fields,
    validate_workflow_yaml,
)


@dataclass
class VerifyResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    flow_name: str | None = None
    node_names: list[str] = field(default_factory=list)
    data: dict[str, Any] | None = None


def _make_stub_model(name: str, *, kind: str, state_fields: list[str] | None = None) -> type:
    if kind == "input":
        fields = [("text", str, "")]
    elif kind == "output":
        fields = [("result", str, "")]
    elif kind == "deps":
        fields = [("settings", dict, field(default_factory=dict))]
    else:
        fields = [
            ("note", str | None, None),
            ("draft", str | None, None),
        ]
        for sf in (state_fields or []):
            if sf not in ("note", "draft"):
                fields.append((sf, str, ""))
    return make_dataclass(name, fields)


async def _noop(ctx: Any) -> None:
    return None


async def _always_true(ctx: Any) -> bool:
    return True


async def _finish_stub(ctx: Any) -> Any:
    return None


def _compile_with_stubs(data: dict[str, Any]):
    """Register stubs + compile. Returns (flow, func_reg, state_reg) or raises."""
    func_reg = FunctionRegistry()
    state_reg = StateRegistry()

    fns, _ = collect_stubs(data)
    state_name = str(data["state_model"])
    extra_fields = derive_state_fields(data, fns)
    state_reg.register(state_name, _make_stub_model(state_name, kind="state", state_fields=extra_fields))

    if data.get("input_model"):
        state_reg.register(str(data["input_model"]), _make_stub_model(str(data["input_model"]), kind="input"))
    if data.get("output_model"):
        state_reg.register(str(data["output_model"]), _make_stub_model(str(data["output_model"]), kind="output"))
    if data.get("deps_model"):
        state_reg.register(str(data["deps_model"]), _make_stub_model(str(data["deps_model"]), kind="deps"))

    for fn in fns:
        kind = classify_fn(fn)
        if kind == "bool":
            func_reg.register(fn, _always_true)
        elif kind == "finish":
            func_reg.register(fn, _finish_stub)
        else:
            func_reg.register(fn, _noop)

    from graphet.specs.workflow import WorkflowSpec
    spec = WorkflowSpec.model_validate(data)
    flow = WorkflowCompiler(func_reg, state_reg).compile(spec)
    return flow, func_reg, state_reg


def compile_generated_yaml(yaml_text: str) -> VerifyResult:
    """Validate + compile with ephemeral stubs."""
    ok, errors, data = validate_workflow_yaml(yaml_text)
    if not ok or not data:
        return VerifyResult(ok=False, errors=list(errors))

    try:
        flow, _, _ = _compile_with_stubs(data)
        return VerifyResult(
            ok=True,
            flow_name=getattr(flow, "name", None) or data.get("name"),
            node_names=list(flow.nodes.keys()) if hasattr(flow, "nodes") else [],
            data=data,
        )
    except Exception as exc:
        return VerifyResult(ok=False, errors=[str(exc)], data=data)


async def dry_run_generated_yaml(yaml_text: str) -> VerifyResult:
    """Validate + compile + dry-run path trace (no real LLM work)."""
    ok, errors, data = validate_workflow_yaml(yaml_text)
    if not ok or not data:
        return VerifyResult(ok=False, errors=list(errors))

    try:
        flow, func_reg, state_reg = _compile_with_stubs(data)

        from graphet import FlowTestHarness
        from graphet.specs.workflow import WorkflowSpec
        spec = WorkflowSpec.model_validate(data)

        input_obj = None
        if spec.input_model:
            input_type = state_reg.get(spec.input_model)
            try:
                input_obj = input_type(text="verify dry-run")
            except TypeError:
                input_obj = input_type()  # type: ignore[call-arg]

        async with FlowTestHarness(flow) as h:
            path = await h.dry_run(input=input_obj) if input_obj is not None else await h.dry_run()

        return VerifyResult(
            ok=True,
            flow_name=flow.name,
            node_names=list(path) if path else list(flow.nodes.keys()),
            data=data,
        )
    except Exception as exc:
        return VerifyResult(ok=False, errors=[str(exc)], data=data)
