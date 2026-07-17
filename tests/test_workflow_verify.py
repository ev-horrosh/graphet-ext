"""Compile / dry-run verification for generated YAML."""

import pytest

from graphet_ext.workflow.verify import compile_generated_yaml, dry_run_generated_yaml

GOOD = """
name: verify_demo
version: 1
state_model: DemoState
input_model: DemoInput
output_model: DemoOutput
nodes:
  work:
    type: step
    function: work
    timeout: 30.0
  finish:
    type: step
    function: finish
edges:
  - from: start
    to: work
  - from: work
    to: finish
  - from: finish
    to: end
"""

BAD_EDGE = """
name: bad
version: 1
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


def test_compile_good_yaml() -> None:
    r = compile_generated_yaml(GOOD)
    assert r.ok, r.errors
    assert r.flow_name == "verify_demo"
    assert "work" in r.node_names
    assert "finish" in r.node_names


def test_compile_bad_yaml() -> None:
    r = compile_generated_yaml(BAD_EDGE)
    assert not r.ok
    assert r.errors


@pytest.mark.asyncio
async def test_dry_run_good_yaml() -> None:
    r = await dry_run_generated_yaml(GOOD)
    assert r.ok, r.errors
    # path should include start/work/finish/end-ish
    assert r.node_names
