"""Standalone YAML author system prompt (no external references)."""

from graphet_ext.workflow.patterns import yaml_author_system_prompt


def test_system_prompt_is_independent_knowledge() -> None:
    text = yaml_author_system_prompt()
    # must not point at external resources
    assert "pattern card" not in text.lower()
    assert "playground" not in text.lower()
    assert "examples/" not in text
    assert "/home/" not in text
    assert "see pattern" not in text.lower()
    # must contain real rules + examples
    assert "draft_critique_revise" in text
    assert "extract_validate_repair" in text
    assert "max_iters" in text
    assert "timeout" in text
    assert "type: route" in text
    assert "human_gate" in text
    assert "spread" in text
    assert "sequential_loop" in text
    assert "orchestrator_worker" in text
    assert "subflow" in text
    # decision + naming guidance for intelligent authoring
    assert "How to decide the pattern" in text
    assert "Naming rules" in text
    assert "Quick decision cheatsheet" in text
