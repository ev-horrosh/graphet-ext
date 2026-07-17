"""Plain scaffold from YAML (no LLM/code token guessing)."""

from pathlib import Path

import pytest

from graphet_ext.workflow.codegen import scaffold_from_yaml, write_scaffold

SAMPLE = """
name: triage
version: 1
state_model: TriageState
input_model: TriageInput
output_model: TriageResult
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
scaffold:
  agents:
    extract:
      system_prompt: Extract structured data from the input text.
      output_type: ExtractOut
      output_fields:
        input_text: str
        extracted_data: str
        intent: str
      reads:
        - text
      writes:
        - intent
        - draft
"""

WITH_LOOP = """
name: polish
version: 1
state_model: S
input_model: I
output_model: O
nodes:
  r:
    type: route
    selector: state.needs_kb
    routes:
      "yes": a
      "no": b
    fallback: b
  a:
    type: step
    function: a
  b:
    type: draft_critique_revise
    draft: draft
    critique: critique_feedback
    revise: revise
    max_iters: 2
    on_fail: finish
  finish:
    type: step
    function: finish
edges:
  - from: start
    to: r
  - from: a
    to: b
  - from: b
    to: finish
  - from: finish
    to: end
scaffold:
  state_fields:
    needs_kb: str
  agents:
    a:
      system_prompt: Process step A.
      output_type: AOut
      output_fields:
        output: str
      reads:
        - text
      writes:
        - note
    draft:
      system_prompt: Draft content based on context.
      output_type: DraftOut
      output_fields:
        content: str
        tone: str
      reads:
        - draft
        - intent
      writes:
        - draft
    revise:
      system_prompt: Revise the draft based on critique.
      output_type: ReviseOut
      output_fields:
        content: str
      reads:
        - draft
        - intent
      writes:
        - draft
"""


def test_scaffold_basic() -> None:
    sc = scaffold_from_yaml(SAMPLE)
    assert "class TriageState" in sc.models_py
    assert "async def extract" in sc.functions_py
    assert "async def finish" in sc.functions_py
    assert sc.ai_agents_py is not None
    assert "extract_agent" in sc.ai_agents_py
    assert "Agent(" in sc.ai_agents_py
    assert "_resolve_model" in sc.functions_py


def test_scaffold_route_fields_and_critique_bool() -> None:
    sc = scaffold_from_yaml(WITH_LOOP)
    assert 'needs_kb: str = ""' in sc.models_py
    assert "async def critique_feedback(ctx) -> bool:" in sc.functions_py
    assert "async def draft" in sc.functions_py


def test_write_scaffold(tmp_path: Path) -> None:
    pkg_dir = tmp_path / "agents" / "pkg"
    paths = write_scaffold(scaffold_from_yaml(SAMPLE), pkg_dir, overwrite=True)
    names = {p.name for p in paths}
    # yaml is named after the workflow name ("triage"), not the folder
    assert "triage.yaml" in names
    assert "models.py" in names
    assert "functions.py" in names
    assert "run.py" in names
    assert "__init__.py" in names
    assert "ai_agents.py" in names
    assert "__main__.py" in names
    assert "main.py" in names
    # main.py at project root, yaml next to package, Python files inside package
    assert (tmp_path / "main.py").exists()
    assert (tmp_path / "agents" / "triage.yaml").exists()


def test_scaffold_generates_real_agents() -> None:
    sc = scaffold_from_yaml(SAMPLE)
    # ai_agents.py should have Agent factories
    assert sc.ai_agents_py is not None
    assert "Agent(" in sc.ai_agents_py
    assert "system_prompt" in sc.ai_agents_py
    assert "extract_agent" in sc.ai_agents_py
    # functions.py should call agents, not have TODO stubs
    assert "_resolve_model" in sc.functions_py
    assert "await extract_agent" in sc.functions_py
    assert "TODO" not in sc.functions_py
    # models.py should have pydantic import (for output types in ai_agents)
    assert "BaseModel" in sc.models_py


def test_scaffold_route_with_agents() -> None:
    sc = scaffold_from_yaml(WITH_LOOP)
    # draft/critique/revise loop — draft and revise should be agents
    assert sc.ai_agents_py is not None
    assert "draft_agent" in sc.ai_agents_py
    assert "revise_agent" in sc.ai_agents_py
    # critique_feedback is a bool gate, NOT an agent
    assert "critique_feedback_agent" not in (sc.ai_agents_py or "")
    # functions should have agent calls for draft/revise, bool for critique
    assert "await draft_agent" in sc.functions_py
    assert "await revise_agent" in sc.functions_py
    assert "async def critique_feedback(ctx) -> bool:" in sc.functions_py


# ── Scaffold section tests ──────────────────────────────────────────────

SAMPLE_WITH_SCAFFOLD = """
name: email_triage
version: 1
state_model: EmailState
input_model: EmailInput
output_model: EmailResult
nodes:
  extract:
    type: step
    function: extract
    timeout: 60.0
  classify:
    type: step
    function: classify
    timeout: 45.0
  route_by_intent:
    type: route
    selector: state.intent
    routes:
      urgent: draft
      normal: finish
    fallback: finish
  draft:
    type: step
    function: draft
    timeout: 60.0
  finish:
    type: step
    function: finish
edges:
  - from: start
    to: extract
  - from: extract
    to: classify
  - from: classify
    to: route_by_intent
  - from: draft
    to: finish
  - from: finish
    to: end
scaffold:
  state_fields:
    intent: str
    priority: str
  agents:
    extract:
      system_prompt: |
        Extract structured data from the input text.
        Identify intent and key information.
      output_type: ExtractOut
      output_fields:
        input_text: str
        extracted_data: str
        intent: str
      reads:
        - text
      writes:
        - intent
        - draft
    classify:
      system_prompt: |
        Classify the input by intent and urgency.
      output_type: ClassifyOut
      output_fields:
        category: str
        priority: str
        confidence: str
      reads:
        - draft
        - intent
      writes:
        - intent
        - priority
    draft:
      system_prompt: |
        Draft a response based on the intent and priority.
      output_type: DraftOut
      output_fields:
        content: str
        tone: str
      reads:
        - draft
        - intent
        - priority
      writes:
        - draft
"""


def test_scaffold_from_rich_yaml() -> None:
    """Scaffold section is read and used for agent generation."""
    sc = scaffold_from_yaml(SAMPLE_WITH_SCAFFOLD)

    # workflow.yaml should NOT contain the scaffold section
    assert "scaffold:" not in sc.workflow_yaml

    # ai_agents.py should have exact prompts from scaffold
    assert sc.ai_agents_py is not None
    assert "Extract structured data from the input text." in sc.ai_agents_py
    assert "Classify the input by intent and urgency." in sc.ai_agents_py
    assert "Draft a response based on the intent and priority." in sc.ai_agents_py

    # Output types should match scaffold
    assert "class ExtractOut(BaseModel):" in sc.ai_agents_py
    assert "class ClassifyOut(BaseModel):" in sc.ai_agents_py
    assert "class DraftOut(BaseModel):" in sc.ai_agents_py

    # Agent factories
    assert "extract_agent" in sc.ai_agents_py
    assert "classify_agent" in sc.ai_agents_py
    assert "draft_agent" in sc.ai_agents_py

    # State fields from scaffold
    assert 'intent: str = ""' in sc.models_py
    assert 'priority: str = ""' in sc.models_py

    # functions.py should use scaffold read/write mappings
    assert "await extract_agent" in sc.functions_py
    assert "await classify_agent" in sc.functions_py
    assert "await draft_agent" in sc.functions_py


def test_scaffold_strips_section_from_yaml() -> None:
    """The scaffold section is stripped from the workflow.yaml output."""
    sc = scaffold_from_yaml(SAMPLE_WITH_SCAFFOLD)
    assert "scaffold:" not in sc.workflow_yaml
    assert "agents:" not in sc.workflow_yaml
    # But the graphet YAML should still be valid
    assert "name: email_triage" in sc.workflow_yaml
    assert "nodes:" in sc.workflow_yaml


def test_scaffold_requires_section() -> None:
    """YAML without scaffold section raises ValueError."""
    with pytest.raises(ValueError, match="scaffold"):
        scaffold_from_yaml("""
name: triage
version: 1
state_model: TriageState
input_model: TriageInput
output_model: TriageResult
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
""")


def test_scaffold_validate_strips_scaffold() -> None:
    """validate_workflow_yaml strips scaffold before WorkflowSpec validation."""
    from graphet_ext.workflow.yaml_creator import validate_workflow_yaml
    ok, errors, data = validate_workflow_yaml(SAMPLE_WITH_SCAFFOLD)
    assert ok, errors
    assert data is not None
    # scaffold should still be in the returned data
    assert "scaffold" in data
    # But the spec validation should have passed (no unknown fields)
