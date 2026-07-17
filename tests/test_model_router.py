"""Model router."""

from __future__ import annotations

from graphet_ext.runtime.deps import ExtSettings
from graphet_ext.runtime.models import ModelRouter, resolve_step_model, step_meta


def test_for_step() -> None:
    r = ModelRouter(default="cheap", strong="strong")
    assert r.for_step("classify") == "cheap"
    assert r.for_step("extract") == "cheap"
    assert r.for_step("draft") == "strong"
    assert r.for_step("revise_reply") == "strong"
    assert r.for_step("finish") == "cheap"


def test_from_settings() -> None:
    s = ExtSettings(model="m1", strong_model="m2")
    r = ModelRouter.from_settings(s)
    assert r.for_step("draft") == "m2"
    assert r.for_step("classify") == "m1"


def test_resolve_step_model() -> None:
    class D:
        model = "override"
        settings = ExtSettings(model="m1", strong_model="m2")

    assert resolve_step_model(D(), step="default") == "override"
    assert resolve_step_model(D(), step="draft") == "m2"


def test_step_meta() -> None:
    m = step_meta("draft")
    assert m["timeout"] == 90.0
    assert step_meta("unknown_xyz")["timeout"] == 60.0
