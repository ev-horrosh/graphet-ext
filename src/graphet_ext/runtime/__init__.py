"""Optional graphet-facing helpers: run_id, gates, approvals, forensics, deps, tools."""

from graphet_ext.runtime.approval import decide_gate, get_gate, list_inbox
from graphet_ext.runtime.approval_ui import (
    make_token,
    render_gate_html,
    render_inbox_html,
    serve_approvals,
    verify_token,
)
from graphet_ext.runtime.deps import AppDeps, ExtSettings, build_app_deps, load_settings, require_openai_key
from graphet_ext.runtime.gates import WaitingGate, list_waiting_gates, resume_waiting_gate
from graphet_ext.runtime.inspect import RunReport, format_run_report, inspect_run
from graphet_ext.runtime.link import link_interaction_run
from graphet_ext.runtime.models import ModelRouter, resolve_step_model, step_meta
from graphet_ext.runtime.run_ids import last_run_id, run_id_from
from graphet_ext.runtime.tools import ToolRegistry, ToolSpec, default_demo_registry

__all__ = [
    "AppDeps",
    "ExtSettings",
    "ModelRouter",
    "RunReport",
    "ToolRegistry",
    "ToolSpec",
    "WaitingGate",
    "build_app_deps",
    "decide_gate",
    "default_demo_registry",
    "format_run_report",
    "get_gate",
    "inspect_run",
    "last_run_id",
    "link_interaction_run",
    "list_inbox",
    "list_waiting_gates",
    "load_settings",
    "make_token",
    "render_gate_html",
    "render_inbox_html",
    "require_openai_key",
    "resolve_step_model",
    "resume_waiting_gate",
    "run_id_from",
    "serve_approvals",
    "step_meta",
    "verify_token",
]
