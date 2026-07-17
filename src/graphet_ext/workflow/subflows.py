"""Catalog of reusable subflow / fragment builders (Tier B)."""

from __future__ import annotations

from typing import Any, Callable

Builder = Callable[[], Any]  # LLMFlow or workflow dict


class SubflowCatalog:
    """Register named builders for child flows or YAML fragments."""

    def __init__(self) -> None:
        self._builders: dict[str, Builder] = {}

    def register(self, name: str, builder: Builder) -> None:
        name = name.strip()
        if not name:
            raise ValueError("subflow name is required")
        self._builders[name] = builder

    def get(self, name: str) -> Builder:
        try:
            return self._builders[name]
        except KeyError as exc:
            raise KeyError(f"unknown subflow: {name!r}") from exc

    def build(self, name: str) -> Any:
        return self.get(name)()

    def names(self) -> list[str]:
        return sorted(self._builders)

    def __contains__(self, name: str) -> bool:
        return name in self._builders


def register_builtin_subflows(catalog: SubflowCatalog | None = None) -> SubflowCatalog:
    """Register pattern-lib based mini workflows as builders."""
    from graphet_ext.workflow import patterns_lib as pl

    cat = catalog or SubflowCatalog()

    cat.register(
        "intake_extract",
        lambda: pl.linear_pipeline(
            "intake_extract",
            ["extract", "finish"],
            state_model="IntakeState",
            input_model="IntakeInput",
            output_model="IntakeResult",
        ),
    )
    cat.register(
        "human_approve",
        lambda: pl.review_then_publish(
            "human_approve",
            draft_fn="draft",
            gate_name="human_review",
            finish_fn="finish",
        ),
    )
    cat.register(
        "escalate_ladder",
        lambda: pl.escalate_ladder("escalate_ladder"),
    )
    cat.register(
        "route_polish",
        lambda: pl.route_then_polish("route_polish"),
    )
    return cat
