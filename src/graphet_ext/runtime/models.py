"""Model routing + per-step timeout defaults (Tier B)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# YAML node metadata suggestions by semantic step kind
STEP_DEFAULTS: dict[str, dict[str, float | int]] = {
    "extract": {"timeout": 60.0, "retries": 1},
    "classify": {"timeout": 45.0, "retries": 1},
    "draft": {"timeout": 90.0, "retries": 1},
    "revise": {"timeout": 90.0, "retries": 1},
    "critique": {"timeout": 45.0, "retries": 0},
    "calculate": {"timeout": 60.0, "retries": 1},
    "knowledge": {"timeout": 60.0, "retries": 1},
    "finish": {"timeout": 15.0, "retries": 0},
    "default": {"timeout": 60.0, "retries": 0},
}

_CHEAP = frozenset({"extract", "classify", "route", "tag", "score", "cheap"})
_STRONG = frozenset(
    {"draft", "revise", "critique", "write", "synthesize", "plan", "strong", "repair"}
)


@dataclass
class ModelRouter:
    """Map step kinds to model ids (cheap vs strong)."""

    default: str = "openai:gpt-5.4-nano"
    strong: str | None = None
    classify: str | None = None

    @classmethod
    def from_settings(cls, settings: Any) -> ModelRouter:
        default = getattr(settings, "model", None) or "openai:gpt-5.4-nano"
        strong = getattr(settings, "strong_model", None) or default
        return cls(default=default, strong=strong, classify=None)

    def for_step(self, step_kind: str) -> str:
        kind = (step_kind or "default").lower().strip()
        if kind in _STRONG or any(k in kind for k in ("draft", "revise", "critique", "write")):
            return self.strong or self.default
        if kind in _CHEAP or any(k in kind for k in ("classif", "extract", "tag")):
            return self.classify or self.default
        return self.default


def step_meta(kind: str) -> dict[str, float | int]:
    """Return timeout/retries defaults for a step kind (for YAML nodes)."""
    kind = (kind or "default").lower()
    if kind in STEP_DEFAULTS:
        return dict(STEP_DEFAULTS[kind])
    for key, meta in STEP_DEFAULTS.items():
        if key != "default" and key in kind:
            return dict(meta)
    return dict(STEP_DEFAULTS["default"])


def resolve_step_model(
    ctx_or_deps: Any,
    *,
    step: str = "default",
    router: ModelRouter | None = None,
) -> str:
    """Resolve model string from deps/settings/ctx.

    Order: explicit deps.model for default only when step is default;
    else router.for_step; else env-ish defaults on deps.settings.
    """
    deps = ctx_or_deps
    if hasattr(ctx_or_deps, "deps"):
        deps = getattr(ctx_or_deps, "deps", None) or ctx_or_deps

    if router is None:
        settings = getattr(deps, "settings", None)
        if settings is not None:
            router = ModelRouter.from_settings(settings)
        else:
            model = getattr(deps, "model", None) or "openai:gpt-5.4-nano"
            router = ModelRouter(default=str(model), strong=str(model))

    # Allow deps.model to override default path
    if step in ("default", "", "general") and getattr(deps, "model", None):
        return str(deps.model)

    return router.for_step(step)
