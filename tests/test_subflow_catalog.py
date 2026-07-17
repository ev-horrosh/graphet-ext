"""Subflow catalog."""

from __future__ import annotations

import pytest

from graphet_ext.workflow.subflows import SubflowCatalog, register_builtin_subflows
from graphet_ext.workflow.yaml_creator import validate_workflow_yaml
from graphet_ext.workflow.patterns_lib import to_yaml


def test_register_get() -> None:
    cat = SubflowCatalog()
    cat.register("x", lambda: {"name": "x"})
    assert cat.build("x")["name"] == "x"
    assert "x" in cat
    with pytest.raises(KeyError):
        cat.get("missing")


def test_builtins_validate() -> None:
    cat = register_builtin_subflows()
    assert "intake_extract" in cat.names()
    for name in cat.names():
        doc = cat.build(name)
        ok, errors, _ = validate_workflow_yaml(to_yaml(doc))
        assert ok, f"{name}: {errors}"
