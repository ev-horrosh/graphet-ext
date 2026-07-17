"""Static analysis reviewer for scaffolded workflow output.

Catches common code-generation bugs without needing a live LLM:
missing functions, broken f-strings, state field mismatches,
duplicate edges, orphaned nodes, etc.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any

import yaml


@dataclass
class ReviewIssue:
    severity: str  # "error" | "warning"
    file: str  # "functions.py" | "workflow.yaml" | "ai_agents.py" | "models.py"
    message: str
    line: int | None = None


@dataclass
class ReviewResult:
    ok: bool
    issues: list[ReviewIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[ReviewIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[ReviewIssue]:
        return [i for i in self.issues if i.severity == "warning"]


def review_scaffold(
    workflow_yaml: str,
    functions_py: str,
    models_py: str,
    ai_agents_py: str | None = None,
) -> ReviewResult:
    """Run all static checks on generated scaffold files."""
    issues: list[ReviewIssue] = []

    issues += _check_yaml_syntax(workflow_yaml)
    issues += _check_python_syntax(functions_py, "functions.py")
    issues += _check_python_syntax(models_py, "models.py")
    if ai_agents_py:
        issues += _check_python_syntax(ai_agents_py, "ai_agents.py")

    data = _parse_yaml(workflow_yaml)
    if data:
        issues += _check_duplicate_edges(data, workflow_yaml)
        issues += _check_orphaned_nodes(data)
        issues += _check_route_selectors(data, models_py)

    if data and ai_agents_py:
        issues += _check_function_references(data, functions_py)
        issues += _check_state_fields(data, functions_py, models_py)
        issues += _check_resolve_model(functions_py, ai_agents_py)
        issues += _check_prompt_fstrings(functions_py)
        issues += _check_output_type_fields(data, functions_py, ai_agents_py)
        issues += _check_unused_imports(ai_agents_py)

    ok = not any(i.severity == "error" for i in issues)
    return ReviewResult(ok=ok, issues=issues)


def auto_fix(
    workflow_yaml: str,
    functions_py: str,
    models_py: str,
    ai_agents_py: str | None = None,
) -> tuple[str, str, str, str | None, list[str]]:
    """Apply automatic fixes. Returns (fixed_yaml, fixed_functions, fixed_models, fixed_agents, fixes)."""
    fixes: list[str] = []

    workflow_yaml, y_fixes = _fix_duplicate_edges(workflow_yaml)
    fixes.extend(y_fixes)

    functions_py, f_fixes = _fix_prompt_fstrings(functions_py)
    fixes.extend(f_fixes)

    return workflow_yaml, functions_py, models_py, ai_agents_py, fixes


# ── YAML checks ────────────────────────────────────────────────────────


def _parse_yaml(text: str) -> dict[str, Any] | None:
    try:
        d = yaml.safe_load(text)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def _check_yaml_syntax(text: str) -> list[ReviewIssue]:
    try:
        yaml.safe_load(text)
    except yaml.YAMLError as e:
        return [ReviewIssue("error", "workflow.yaml", f"YAML syntax error: {e}")]
    return []


def _check_duplicate_edges(data: dict[str, Any], raw_yaml: str) -> list[ReviewIssue]:
    edges = data.get("edges") or []
    seen: set[tuple[str, str]] = set()
    dupes: list[ReviewIssue] = []
    for e in edges:
        key = (str(e.get("from", "")), str(e.get("to", "")))
        if key in seen:
            dupes.append(
                ReviewIssue("warning", "workflow.yaml", f"Duplicate edge: {key[0]} → {key[1]}")
            )
        seen.add(key)
    return dupes


def _check_orphaned_nodes(data: dict[str, Any]) -> list[ReviewIssue]:
    nodes = data.get("nodes") or {}
    edges = data.get("edges") or []
    node_names = set(nodes.keys()) | {"start", "end"}
    targets = {str(e.get("to", "")) for e in edges}
    sources = {str(e.get("from", "")) for e in edges}
    issues: list[ReviewIssue] = []
    for name in nodes:
        if name not in targets and name not in sources:
            issues.append(ReviewIssue("warning", "workflow.yaml", f"Orphaned node: {name}"))
    return issues


def _check_route_selectors(data: dict[str, Any], models_py: str) -> list[ReviewIssue]:
    nodes = data.get("nodes") or {}
    issues: list[ReviewIssue] = []
    for _name, spec in nodes.items():
        if not isinstance(spec, dict) or spec.get("type") != "route":
            continue
        selector = str(spec.get("selector", ""))
        # selector format: "state.field_name"
        field_name = selector.removeprefix("state.").strip()
        if field_name and field_name not in models_py:
            issues.append(
                ReviewIssue(
                    "error",
                    "workflow.yaml",
                    f"Route selector field '{field_name}' not in models.py state class",
                )
            )
    return issues


# ── Python checks ──────────────────────────────────────────────────────


def _check_python_syntax(source: str, filename: str) -> list[ReviewIssue]:
    try:
        ast.parse(source, filename=filename)
    except SyntaxError as e:
        return [ReviewIssue("error", filename, f"Syntax error: {e.msg}", line=e.lineno)]
    return []


def _check_function_references(data: dict[str, Any], functions_py: str) -> list[ReviewIssue]:
    nodes = data.get("nodes") or {}
    issues: list[ReviewIssue] = []
    for name, spec in nodes.items():
        if not isinstance(spec, dict):
            continue
        fn = spec.get("function")
        if fn and f"def {fn}" not in functions_py:
            issues.append(
                ReviewIssue("error", "functions.py", f"Missing function definition: {fn}")
            )
    return issues


def _check_state_fields(data: dict[str, Any], functions_py: str, models_py: str) -> list[ReviewIssue]:
    """Check that state fields read/written in functions.py exist in models.py."""
    issues: list[ReviewIssue] = []

    # Extract state class fields from models.py
    state_fields = _extract_state_fields(models_py)
    if not state_fields:
        return issues

    # Find all ctx.state.X occurrences
    all_refs = set(re.findall(r"ctx\.state\.(\w+)", functions_py))

    # Writes: lines containing ctx.state.X = (but not inside getattr or or-expressions)
    writes = set()
    for line in functions_py.splitlines():
        if re.search(r"ctx\.state\.(\w+)\s*=", line):
            m = re.search(r"ctx\.state\.(\w+)\s*=", line)
            if m:
                writes.add(m.group(1))

    reads = all_refs - writes

    for w in writes:
        if w not in state_fields and w not in ("note", "draft"):
            issues.append(
                ReviewIssue("error", "functions.py", f"Writes undeclared state field: {w}")
            )

    for r in reads:
        if r not in state_fields and r not in ("note", "draft"):
            issues.append(
                ReviewIssue("warning", "functions.py", f"Reads undeclared state field: {r}")
            )

    return issues


def _extract_state_fields(models_py: str) -> set[str]:
    """Extract field names from the state dataclass in models.py."""
    fields: set[str] = set()
    in_state_class = False
    class_indent = 0
    for line in models_py.splitlines():
        raw_indent = len(line) - len(line.lstrip())
        stripped = line.strip()
        if stripped.startswith("class ") and "State" in stripped:
            in_state_class = True
            class_indent = raw_indent
            continue
        if in_state_class:
            # Exit if we hit a line at class level or above (same indent, not a field)
            if raw_indent <= class_indent and stripped:
                in_state_class = False
                continue
        if in_state_class:
            m = re.match(r"(\w+)\s*[:=]", stripped)
            if m:
                fields.add(m.group(1))
    return fields


def _check_resolve_model(functions_py: str, ai_agents_py: str) -> list[ReviewIssue]:
    issues: list[ReviewIssue] = []
    # functions.py calls _resolve_model but doesn't define it
    fn_uses = "_resolve_model(" in functions_py and "def _resolve_model" not in functions_py
    if fn_uses and "def _resolve_model" not in ai_agents_py:
        issues.append(
            ReviewIssue(
                "error",
                "functions.py",
                "_resolve_model used in functions.py but not defined in either file",
            )
        )
    return issues


def _check_prompt_fstrings(functions_py: str) -> list[ReviewIssue]:
    """Detect broken f-string patterns in generated prompt code."""
    issues: list[ReviewIssue] = []
    for i, line in enumerate(functions_py.splitlines(), 1):
        stripped = line.strip()
        if not stripped.startswith("prompt"):
            continue
        # Literal {text} without f-string prefix
        if re.search(r'(?<!f)"[^"]*\{text\}[^"]*"', stripped) and "f'" not in stripped and 'f"' not in stripped:
            issues.append(
                ReviewIssue("error", "functions.py", "Prompt has literal {text} without f-prefix", line=i)
            )
        # Double-brace {{ctx.state.X}} in non-f-string
        if "{{ctx.state." in stripped and "f'" not in stripped and 'f"' not in stripped:
            issues.append(
                ReviewIssue(
                    "error",
                    "functions.py",
                    "Prompt has double-brace {{ctx.state.X}} — should be single-brace in f-string",
                    line=i,
                )
            )
    return issues


def _check_output_type_fields(data: dict, functions_py: str, ai_agents_py: str) -> list[ReviewIssue]:
    """Check that output type fields match what functions.py writes to state."""
    issues: list[ReviewIssue] = []
    # Find output type classes in ai_agents.py
    type_fields = _extract_output_type_fields(ai_agents_py)
    if not type_fields:
        return issues

    # For each agent, check that its output type has fields that functions.py reads via result.output.X
    for type_name, fields in type_fields.items():
        for field_name in fields:
            # Check if functions.py accesses this field
            pattern = f"result.output.{field_name}"
            if pattern not in functions_py and f"'{field_name}'" not in functions_py:
                issues.append(
                    ReviewIssue(
                        "warning",
                        "functions.py",
                        f"Output type {type_name}.{field_name} is never read by functions.py",
                    )
                )
    return issues


def _extract_output_type_fields(ai_agents_py: str) -> dict[str, set[str]]:
    """Extract field names from BaseModel subclasses in ai_agents.py."""
    result: dict[str, set[str]] = {}
    current_class: str | None = None
    for line in ai_agents_py.splitlines():
        stripped = line.strip()
        m = re.match(r"class (\w+)\(BaseModel\):", stripped)
        if m:
            current_class = m.group(1)
            result[current_class] = set()
            continue
        if current_class and stripped.startswith(("class ", "def ", "@")):
            if stripped.startswith("class "):
                current_class = None
            continue
        if current_class:
            fm = re.match(r"(\w+)\s*:", stripped)
            if fm:
                result[current_class].add(fm.group(1))
    return result


def _check_unused_imports(ai_agents_py: str) -> list[ReviewIssue]:
    """Check for imports that are never used in the file."""
    issues: list[ReviewIssue] = []
    lines = ai_agents_py.splitlines()
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        # Check pydantic_ai imports specifically
        if "NativeTool" in stripped and "NativeTool" not in "".join(lines[i:]):
            issues.append(ReviewIssue("warning", "ai_agents.py", "Unused import: NativeTool", line=i))
        if "CodeExecutionTool" in stripped and "CodeExecutionTool" not in "".join(lines[i:]):
            issues.append(
                ReviewIssue("warning", "ai_agents.py", "Unused import: CodeExecutionTool", line=i)
            )
    return issues


# ── Auto-fixers ────────────────────────────────────────────────────────


def _fix_duplicate_edges(raw_yaml: str) -> tuple[str, list[str]]:
    """Remove duplicate edges from workflow YAML."""
    data = yaml.safe_load(raw_yaml)
    if not isinstance(data, dict) or "edges" not in data:
        return raw_yaml, []

    seen: set[tuple[str, str]] = set()
    clean: list[dict] = []
    fixes: list[str] = []
    for e in data["edges"]:
        key = (str(e.get("from", "")), str(e.get("to", "")))
        if key in seen:
            fixes.append(f"Removed duplicate edge: {key[0]} → {key[1]}")
            continue
        seen.add(key)
        clean.append(e)

    data["edges"] = clean
    return yaml.dump(data, default_flow_style=False, sort_keys=False), fixes


def _fix_prompt_fstrings(functions_py: str) -> tuple[str, list[str]]:
    """Fix broken f-string patterns in prompt assignments."""
    fixes: list[str] = []
    lines = functions_py.splitlines()
    result: list[str] = []

    for line in lines:
        stripped = line.strip()
        # Fix: "Input: {text}" → f"Input: {text}"
        if (
            stripped.startswith("prompt = ")
            and "{text}" in stripped
            and "f\"" not in stripped
            and "f'" not in stripped
        ):
            line = line.replace('prompt = "', 'prompt = f"', 1)
            fixes.append("Added f-prefix to prompt with {text}")

        # Fix: "x: {{ctx.state.x}}" → extract variable and use f-string
        if "prompt" in stripped and "{{ctx.state." in stripped:
            # This is harder to auto-fix safely — flag instead
            fixes.append("WARNING: double-brace prompt needs manual review")

        result.append(line)

    return "\n".join(result), fixes
