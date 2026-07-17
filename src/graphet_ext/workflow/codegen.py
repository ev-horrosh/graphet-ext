"""Code generation: scaffold YAML → Python package with real pydantic-ai agents.

The YAML must include a ``scaffold:`` section with agent metadata (prompts,
output fields, read/write mappings).  The generators use it directly — no
inference or guessing.

Also provides the LLM-powered ``ScaffoldAgentAuthor`` that asks an LLM
to generate richer, context-aware agent code from a brief + YAML.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from graphet_ext.workflow.yaml_creator import (
    DEFAULT_MODEL,
    YamlCreateResult,
    classify_fn,
    collect_stubs,
    derive_state_fields,
    validate_workflow_yaml,
    _strip_fences,
)


def _data(yaml_text: str) -> dict[str, Any]:
    try:
        import yaml

        d = yaml.safe_load(yaml_text)
        return d if isinstance(d, dict) else {}
    except Exception:
        _, _, d = validate_workflow_yaml(yaml_text)
        return d or {}


# ── Function classification helpers ─────────────────────────────────────


def _is_agent_fn(name: str, nodes: dict[str, Any]) -> bool:
    """Decide if a function needs a pydantic-ai Agent (LLM or code execution step).

    Returns False for finish, bool gates, knowledge steps, and pure-code helpers.
    Knowledge steps use :class:`~graphet_ext.knowledge.agent.KnowledgeAgentFactory`.
    """
    kind = classify_fn(name)
    if kind != "agent":
        return False
    for spec in nodes.values():
        if not isinstance(spec, dict):
            continue
        t = spec.get("type", "")
        if t in ("draft_critique_revise", "extract_validate_repair"):
            for key in ("draft", "critique", "revise", "extract", "validate", "repair"):
                if spec.get(key) == name:
                    if key in ("critique", "validate"):
                        return False
                    return True
    return True


def _is_knowledge_fn(name: str) -> bool:
    """Domain-neutral knowledge retrieval steps (any vertical)."""
    return classify_fn(name) == "knowledge"


def _is_calc_fn(name: str) -> bool:
    """Detect calculation steps that should use CodeExecutionTool."""
    low = name.lower()
    return (
        "calculat" in low
        or low.startswith("calc")
        or "pricing" in low
        or "estimate" in low
        or "cost" in low
    )


def _knowledge_step_body(fn_name: str, agent_spec: dict[str, Any] | None = None) -> list[str]:
    """Generate a step that loads knowledge via KnowledgeAgentFactory.

    Domain-neutral: any vertical packs under ``kb/`` (or ``ctx.deps.kb_root`` /
    ``GRAPHET_KB_ROOT``). Query is built from inputs + scaffold ``reads``.
    """
    reads = list((agent_spec or {}).get("reads") or [])
    writes = list((agent_spec or {}).get("writes") or [])
    write_field = "kb_context"
    for w in writes:
        if w in ("knowledge_enrichment", "kb_context", "knowledge_snippets") or "knowledge" in w.lower():
            write_field = w
            break
    if writes and write_field not in writes and writes[0]:
        write_field = writes[0]

    state_reads = [r for r in reads if r not in ("text", "kb_root")]
    lines = [
        'model = _resolve_model(getattr(ctx.deps, "model", None))',
        'kb_root = getattr(ctx.deps, "kb_root", None) or os.environ.get("GRAPHET_KB_ROOT", "kb")',
        "query_parts: list[str] = []",
        'for _attr in ("text", "email_raw", "body", "query", "message"):',
        "    _iv = getattr(ctx.inputs, _attr, None)",
        "    if _iv:",
        "        query_parts.append(str(_iv))",
    ]
    for r in state_reads:
        lines.append(f"_v = getattr(ctx.state, {r!r}, None)")
        lines.append("if _v is not None:")
        lines.append("    query_parts.append(str(_v))")
    lines += [
        'query = " ".join(query_parts).strip() or "general"',
        "kb_agent = KnowledgeAgentFactory.from_kb_root(kb_root, model=model, max_concepts=3)",
        "result = await kb_agent.enrich(query)",
    ]
    if write_field == "knowledge_enrichment":
        lines.append("ctx.state.knowledge_enrichment = result")
        lines.append("if hasattr(ctx.state, 'kb_context'):")
        lines.append("    ctx.state.kb_context = result.knowledge_snippets")
    else:
        lines.append(f"ctx.state.{write_field} = result.knowledge_snippets")
        if write_field != "kb_context":
            lines.append("if hasattr(ctx.state, 'kb_context'):")
            lines.append("    ctx.state.kb_context = result.knowledge_snippets")
    return lines


def _pascal(name: str) -> str:
    return "".join(w.capitalize() for w in name.lower().split("_"))


# ── Agent metadata resolver (scaffold required) ─────────────────────────


def _resolve_agent_metadata(
    fn: str,
    scaffold: dict[str, Any],
    nodes: dict[str, Any],
) -> dict[str, Any]:
    """Return agent metadata for a function from the scaffold section."""
    agents = scaffold.get("agents", {})
    a = agents.get(fn)
    if a is None:
        raise ValueError(
            f"Agent '{fn}' not found in scaffold.agents. "
            "Every agent function must have a scaffold entry with "
            "system_prompt, output_type, output_fields, reads, and writes."
        )
    return {
        "type_name": a.get("output_type", f"{_pascal(fn)}Out"),
        "prompt": a.get("system_prompt", f"Process input for {fn}."),
        "fields": a.get("output_fields", {"output": "str"}),
        "reads": a.get("reads", []),
        "writes": a.get("writes", []),
    }


# ── Generators ──────────────────────────────────────────────────────────


def _generate_ai_agents(
    fns: list[str],
    nodes: dict[str, Any],
    scaffold: dict[str, Any],
) -> str:
    """Generate ai_agents.py from scaffold section."""
    agents = scaffold.get("agents", {})
    agent_fns = [fn for fn in fns if _is_agent_fn(fn, nodes) and fn in agents]
    if not agent_fns:
        return ""

    meta: dict[str, dict[str, Any]] = {}
    for fn in agent_fns:
        meta[fn] = _resolve_agent_metadata(fn, scaffold, nodes)

    has_calc = any(_is_calc_fn(fn) for fn in agent_fns)

    lines = [
        '"""Agent factories + system prompts for this workflow.',
        "",
        "Each agent is a factory function: ``agent(model) -> Agent[None, OutputType]``.",
        'Callers override the model via ``ctx.deps.model`` or ``GRAPHET_YAML_MODEL``.',
        '"""',
        "from __future__ import annotations",
        "",
        "import os",
        "from functools import lru_cache",
        "",
        "from pydantic import BaseModel, Field",
        "from pydantic_ai import Agent",
    ]
    if has_calc:
        lines += [
            "from pydantic_ai.capabilities import NativeTool",
            "from pydantic_ai.native_tools import CodeExecutionTool",
        ]
    lines += [
        "",
        "",
        "def _resolve_model(explicit: str | None) -> str:",
        '    """Return model: explicit arg > env var > sensible default."""',
        "    return explicit or os.environ.get('GRAPHET_YAML_MODEL', 'openai:gpt-5.4-nano')",
        "",
        "",
    ]

    seen_types: dict[str, tuple[str, str, dict[str, str]]] = {}
    for fn in agent_fns:
        m = meta[fn]
        if m["type_name"] not in seen_types:
            seen_types[m["type_name"]] = (fn, m["prompt"], m["fields"])

    lines.append("# ── Agent output types ──────────────────────────────────────────────────")
    lines.append("")
    for type_name in sorted(seen_types):
        _fn, _prompt, fields = seen_types[type_name]
        lines.append(f"class {type_name}(BaseModel):")
        lines.append(f'    """Output from the {_fn} agent."""')
        for fname, ftype in fields.items():
            if ftype == "bool":
                lines.append(f"    {fname}: bool")
            else:
                lines.append(f'    {fname}: str = Field(default="")')
        lines.append("")

    lines.append("# ── Agent factories ────────────────────────────────────────────────────")
    lines.append("")
    for fn in agent_fns:
        m = meta[fn]
        type_name = m["type_name"]
        prompt = m["prompt"]
        agent_name = f"{fn}_agent"
        is_calc = _is_calc_fn(fn)

        lines.append(f'INSTRUCTIONS_{fn.upper()} = """\\')
        lines.append(prompt.rstrip())
        lines.append('"""')
        lines.append("")
        lines.append("@lru_cache(maxsize=8)")
        lines.append(f"def {agent_name}(model: str) -> Agent[None, {type_name}]:")
        if is_calc:
            lines.append(
                f"    return Agent(model, output_type={type_name}, "
                f"system_prompt=INSTRUCTIONS_{fn.upper()}, "
                f"capabilities=[NativeTool(CodeExecutionTool())])"
            )
        else:
            lines.append(
                f"    return Agent(model, output_type={type_name}, "
                f"system_prompt=INSTRUCTIONS_{fn.upper()})"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _step_body(
    fn_name: str,
    agent_spec: dict[str, Any],
) -> list[str]:
    """Generate step body from scaffold read/write mappings."""
    reads = agent_spec.get("reads", [])
    writes = agent_spec.get("writes", [])
    agent_name = f"{fn_name}_agent"

    lines = [
        f'model = _resolve_model(getattr(ctx.deps, "model", None))',
    ]

    has_text = "text" in reads
    state_reads = [r for r in reads if r != "text"]

    if has_text:
        lines.append(f'text = getattr(ctx.inputs, "text", "")')
    for r in state_reads:
        lines.append(f"{r} = ctx.state.{r}")

    if not state_reads:
        lines.append('prompt = f"Process the following input:\\n\\n{text}"')
    else:
        parts = []
        if has_text:
            parts.append("Input: {text}")
        for r in state_reads:
            parts.append(f"{r}: {{{r}}}")
        template = "\\n".join(parts)
        lines.append(f'prompt = f"{template}"')

    lines.append(f"result = await {agent_name}(model).run(prompt)")
    for w in writes:
        if w == "draft":
            lines.append(f"ctx.state.draft = result.output.content")
        elif w == "note":
            lines.append(f"ctx.state.note = result.output.output")
        else:
            lines.append(f"ctx.state.{w} = getattr(result.output, '{w}', '')")
    if not writes:
        lines.append(f"ctx.state.note = result.output.output")

    return lines


def _generate_functions(
    fns: list[str],
    nodes: dict[str, Any],
    state: str,
    out: str | None,
    scaffold: dict[str, Any],
) -> str:
    """Generate functions.py from scaffold section."""
    agents = scaffold.get("agents", {})
    agent_fns = [fn for fn in fns if _is_agent_fn(fn, nodes) and fn in agents]
    knowledge_fns = [fn for fn in fns if _is_knowledge_fn(fn)]
    has_agents = len(agent_fns) > 0
    has_knowledge = len(knowledge_fns) > 0

    meta: dict[str, dict[str, Any]] = {}
    for fn in agent_fns:
        meta[fn] = _resolve_agent_metadata(fn, scaffold, nodes)

    lines = [
        '"""Generated steps — names match workflow.yaml."""',
        "from __future__ import annotations",
        "",
    ]

    needs_os = has_agents or has_knowledge
    if needs_os:
        lines += ["import os", ""]

    lines += ["from graphet.register import register", ""]

    if has_knowledge:
        lines.append(
            "from graphet_ext.knowledge.agent import KnowledgeAgentFactory"
        )

    if has_agents:
        lines.append("from .ai_agents import _resolve_model")
        agent_imports = ", ".join(f"{fn}_agent" for fn in agent_fns)
        if agent_imports:
            lines.append(f"from .ai_agents import {agent_imports}")
    elif has_knowledge:
        # knowledge-only packages still need model resolve
        lines += [
            "",
            "def _resolve_model(explicit: str | None) -> str:",
            '    return explicit or os.environ.get("GRAPHET_YAML_MODEL", "openai:gpt-5.4-nano")',
        ]

    if out:
        lines.append(f"from .models import {out}")
    lines.append("")

    for fn in fns:
        kind = classify_fn(fn)
        if kind == "finish" and out:
            lines += [
                "@register",
                f"async def {fn}(ctx) -> {out}:",
                f"    return {out}(result=ctx.state.draft or ctx.state.note or 'ok')",
                "",
            ]
        elif kind == "bool":
            lines += [
                "@register",
                f"async def {fn}(ctx) -> bool:",
                "    return True  # True = valid / done",
                "",
            ]
        elif kind == "knowledge":
            # Optional scaffold metadata for reads/writes; never requires an LLM agent factory
            k_spec = agents.get(fn) if isinstance(agents.get(fn), dict) else {}
            body = _knowledge_step_body(fn, k_spec)
            lines += ["@register", f"async def {fn}(ctx) -> None:"]
            for pline in body:
                lines.append(f"    {pline}")
            lines.append("")
        elif has_agents and fn in meta:
            prompt_body = _step_body(fn, meta[fn])
            lines += ["@register", f"async def {fn}(ctx) -> None:"]
            for pline in prompt_body:
                lines.append(f"    {pline}")
            lines.append("")
        elif kind == "noop":
            lines += [
                "@register",
                f"async def {fn}(ctx) -> None:",
                "    pass  # explicit no-op branch",
                "",
            ]
        else:
            lines += [
                "@register",
                f"async def {fn}(ctx) -> None:",
                f"    ctx.state.note = (ctx.state.note or '') + ' → {fn}'",
                "",
            ]

    return "\n".join(lines).rstrip() + "\n"


# ── Shared run.py template ──────────────────────────────────────────────


def _generate_run_py(input_model: str, workflow_name: str = "workflow", *, note: str = "") -> str:
    """Generate the run.py file content (standalone script for quick testing)."""
    doc = "Compile and run generated workflow."
    if note:
        doc += f" ({note})"
    return f'''"""{doc}"""
from __future__ import annotations

import asyncio
from pathlib import Path

from graphet import WorkflowCompiler, WorkflowEngine
from graphet.persistence import FilePersistence
from graphet.specs import load_workflow_spec
from graphet_ext import load_env

from {workflow_name}. import functions  # noqa: F401
from {workflow_name}.models import {input_model}  # noqa: E402

SPEC = Path(__file__).resolve().parent.parent / "agents" / "{workflow_name}.yaml"


async def main() -> None:
    load_env()
    flow = WorkflowCompiler().compile(load_workflow_spec(SPEC))
    result = await WorkflowEngine(FilePersistence(Path("runs").resolve())).run(
        flow, input={input_model}()
    )
    print(result)


if __name__ == "__main__":
    asyncio.run(main())
'''


def _generate_main_py(workflow_name: str, state_fields: dict[str, str] | None = None) -> str:
    """Generate main.py — FastAPI app using create_app (generic /run/{{workflow}} endpoint).

    This file lives at the project root. Workflow packages live under agents/.
    """
    return f'''"""FastAPI app — {workflow_name} workflow."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from graphet.serve import create_app
from graphet.cli import _import_agents

load_dotenv()

RUNS_DIR = Path("runs").resolve()
_PKG_DIR = Path(__file__).resolve().parent
_AGENTS_DIR = _PKG_DIR / "agents"

_import_agents(_AGENTS_DIR)

app = create_app(flows_dir=_AGENTS_DIR, agents_dir=_AGENTS_DIR, runs_dir=RUNS_DIR)
'''


def _generate_dunder_main_py(workflow_name: str) -> str:
    """Generate __main__.py for ``python -m <name>`` (uvicorn entry point)."""
    return f'''"""Entry point for ``python -m {workflow_name}``."""

import uvicorn
from {workflow_name}.main import app

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
'''


# ── Scaffold YAML stripping ─────────────────────────────────────────────


def _strip_scaffold_from_yaml(yaml_text: str) -> str:
    """Remove the top-level ``scaffold:`` section from YAML text."""
    try:
        import yaml

        data = yaml.safe_load(yaml_text)
        if not isinstance(data, dict) or "scaffold" not in data:
            return yaml_text
        data.pop("scaffold", None)
        return yaml.safe_dump(data, sort_keys=False, default_flow_style=False, allow_unicode=True)
    except Exception:
        return yaml_text


# ── Main scaffold (deterministic) ───────────────────────────────────────


@dataclass
class ScaffoldFiles:
    workflow_yaml: str
    models_py: str
    functions_py: str
    run_py: str
    main_py: str = ""
    dunder_main_py: str = ""
    workflow_name: str = "workflow"
    ai_agents_py: str | None = None
    state_fields: dict[str, str] | None = None


def _review_and_fix(sf: ScaffoldFiles, *, max_iterations: int = 2) -> ScaffoldFiles:
    """Run static review + auto-fix loop on scaffold files."""
    from graphet_ext.workflow.scaffold_review import auto_fix, review_scaffold

    for _ in range(max_iterations):
        result = review_scaffold(
            sf.workflow_yaml,
            sf.functions_py,
            sf.models_py,
            sf.ai_agents_py,
        )
        if result.ok:
            return sf

        y, f, m, a, fixes = auto_fix(
            sf.workflow_yaml,
            sf.functions_py,
            sf.models_py,
            sf.ai_agents_py,
        )
        if not fixes:
            break

        sf = ScaffoldFiles(
            workflow_yaml=y,
            models_py=m,
            functions_py=f,
            run_py=sf.run_py,
            main_py=sf.main_py,
            dunder_main_py=sf.dunder_main_py,
            workflow_name=sf.workflow_name,
            ai_agents_py=a,
            state_fields=sf.state_fields,
        )

    return sf


def scaffold_from_yaml(yaml_text: str, *, package_name: str | None = None) -> ScaffoldFiles:
    """Generate Python package from workflow YAML with a ``scaffold:`` section.

    Raises ``ValueError`` if the YAML lacks a ``scaffold:`` section with
    agent metadata.
    """
    data = _data(yaml_text)
    name = str(data.get("name") or package_name or "workflow")
    state = str(data.get("state_model") or "AppState")
    inp = data.get("input_model")
    out = data.get("output_model")
    deps = data.get("deps_model")
    nodes = data.get("nodes") if isinstance(data.get("nodes"), dict) else {}
    fns, _ = collect_stubs(data)

    scaffold = data.get("scaffold") if isinstance(data.get("scaffold"), dict) else None
    if not scaffold:
        raise ValueError(
            "Workflow YAML must include a 'scaffold:' section. "
            "LLM steps need scaffold.agents (system_prompt, output_type, reads, writes); "
            "knowledge steps use KnowledgeAgentFactory and may omit agent factories. "
            "Use ScaffoldAgentAuthor.generate() or BriefAnalysis to produce one."
        )
    agents_section = scaffold.get("agents") if isinstance(scaffold.get("agents"), dict) else {}
    has_llm_agent_meta = bool(agents_section)
    has_knowledge_steps = any(_is_knowledge_fn(fn) for fn in fns)
    if not has_llm_agent_meta and not has_knowledge_steps:
        raise ValueError(
            "scaffold.agents must list LLM step metadata (system_prompt, output_type, "
            "output_fields, reads, writes), or the workflow must include knowledge steps "
            "(load_kb / knowledge_enricher / …) wired to KnowledgeAgentFactory."
        )

    agents = scaffold.get("agents", {})
    agent_fns = [fn for fn in fns if _is_agent_fn(fn, nodes) and fn in agents]
    has_agents = len(agent_fns) > 0

    # ── models.py ───────────────────────────────────────────────────────
    models: list[str] = [
        '"""Generated models — names come from workflow.yaml."""',
        "from __future__ import annotations",
        "from dataclasses import dataclass, field",
        "from graphet.register import register_model",
        "",
    ]
    if has_agents:
        models.append("from pydantic import BaseModel, Field")
        models.append("")

    if inp:
        models += [
            "@register_model",
            "@dataclass",
            f"class {inp}:",
            '    text: str = ""',
            "",
        ]

    state_field_names = derive_state_fields(data, fns)
    models += [
        "@register_model",
        "@dataclass",
        f"class {state}:",
        "    note: str | None = None",
        "    draft: str | None = None",
    ]
    for sf in state_field_names:
        if sf not in ("note", "draft"):
            models.append(f'    {sf}: str = ""')
    models.append("")

    if out:
        models += [
            "@register_model",
            "@dataclass",
            f"class {out}:",
            '    result: str = ""',
            "",
        ]
    if deps:
        models += [
            "@register_model",
            "@dataclass",
            f"class {deps}:",
            "    settings: dict = field(default_factory=dict)",
            "",
        ]

    # ── ai_agents.py ────────────────────────────────────────────────────
    ai_agents = _generate_ai_agents(fns, nodes, scaffold) if has_agents else None

    # ── functions.py ────────────────────────────────────────────────────
    funcs = _generate_functions(fns, nodes, state, out, scaffold)

    # ── run.py ──────────────────────────────────────────────────────────
    in_name = str(inp or "AppInput")
    run = _generate_run_py(in_name, workflow_name=name)
    state_fields = data.get("scaffold", {}).get("state_fields", {})
    main = _generate_main_py(name, state_fields)
    dunder = _generate_dunder_main_py(name)

    clean_yaml = _strip_scaffold_from_yaml(yaml_text)

    sf = ScaffoldFiles(
        workflow_yaml=clean_yaml if clean_yaml.endswith("\n") else clean_yaml + "\n",
        models_py="\n".join(models).rstrip() + "\n",
        functions_py=funcs,
        run_py=run,
        main_py=main,
        dunder_main_py=dunder,
        workflow_name=name,
        ai_agents_py=ai_agents,
        state_fields=state_fields,
    )

    sf = _review_and_fix(sf, max_iterations=2)

    return sf


def scaffold_from_result(result: YamlCreateResult) -> ScaffoldFiles:
    return scaffold_from_yaml(result.yaml_text, package_name=result.name)


def write_scaffold(
    scaffold: ScaffoldFiles, out_dir: str | Path, *, overwrite: bool = False
) -> list[Path]:
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    # workflow.yaml goes next to the package dir (agents/<name>.yaml)
    yaml_path = root.parent / f"{scaffold.workflow_name}.yaml"
    if yaml_path.exists() and not overwrite:
        raise FileExistsError(str(yaml_path))
    yaml_path.write_text(scaffold.workflow_yaml, encoding="utf-8")
    written.append(yaml_path)

    # Python files go inside the package dir (agents/<name>/)
    pkg_files: dict[str, str] = {
        "models.py": scaffold.models_py,
        "functions.py": scaffold.functions_py,
        "run.py": scaffold.run_py,
        "__init__.py": '"""Generated graphet workflow."""\n',
    }
    if scaffold.dunder_main_py:
        pkg_files["__main__.py"] = scaffold.dunder_main_py
    if scaffold.ai_agents_py:
        pkg_files["ai_agents.py"] = scaffold.ai_agents_py
    for rel, content in pkg_files.items():
        path = root / rel
        if path.exists() and not overwrite:
            raise FileExistsError(str(path))
        path.write_text(content, encoding="utf-8")
        written.append(path)

    # main.py goes to the project root (parent of agents/ dir)
    if scaffold.main_py:
        main_path = root.parent.parent / "main.py"
        if main_path.exists() and not overwrite:
            raise FileExistsError(str(main_path))
        main_path.write_text(scaffold.main_py, encoding="utf-8")
        written.append(main_path)
    return written


# ── LLM-powered scaffold author ─────────────────────────────────────────

SCAFFOLD_DEFAULT_MODEL = os.environ.get("GRAPHET_SCAFFOLD_MODEL") or DEFAULT_MODEL

_SCAFFOLD_KNOWLEDGE = r"""
You generate a runnable graphet workflow Python package from a workflow YAML
and an optional English brief.

The YAML must include a ``scaffold:`` section with agent metadata
(system prompts, output fields, read/write mappings).  Use it verbatim —
do NOT invent new prompts or output types when scaffold data exists.

Emit three complete Python modules (no markdown fences, no ellipsis "...",
no placeholders like pass / TODO / NotImplemented for LLM steps).

## Files you produce

### models_py
- ``from __future__ import annotations``
- ``from dataclasses import dataclass, field``
- ``from pydantic import BaseModel, Field`` when agent outputs need structure
- ``from graphet.register import register_model``
- ``@register_model`` + ``@dataclass`` for input_model, state_model, output_model
- **CRITICAL**: All Pydantic BaseModel fields MUST have defaults (``Field(default=...)`` or ``Field(default_factory=...)``) so the model can be instantiated empty. State dataclasses use ``default_factory`` to create these instances — required fields without defaults cause crashes at runtime.
  (and deps_model if present in YAML)
- State must include every field a step or route will read/write
  (route selectors like state.priority → priority: str = "normal")
- Separate pydantic BaseModel classes for agent structured outputs
  (e.g. ExtractOut, ClassifyOut, DraftOut, CritiqueOut with approved: bool)

### ai_agents_py
- ``from functools import lru_cache``
- ``from pydantic_ai import Agent``
- Import output types from ``.models``
- One constant or string per agent with a **full system prompt** (role, rules,
  what to return, what not to invent)
- Factory functions:
  ```python
  @lru_cache(maxsize=8)
  def extract_agent(model: str) -> Agent[None, ExtractOut]:
      return Agent(model, output_type=ExtractOut, system_prompt=EXTRACT_INSTRUCTIONS)
  ```
- Default model name in comments: openai:gpt-5.4-nano (actual model is passed in)
- Do not hard-code API keys
- Critique / validate agents return a model with ``approved: bool`` (or valid)
  when the step is used as a loop gate

### functions_py
- ``from graphet.register import register``
- Import agents from ``.ai_agents`` and types from ``.models``
- Every function name referenced in the YAML must be ``@register async def``
- LLM steps:
  1. Build a user prompt string (JSON or clear text) with **all needed context**:
     ctx.inputs fields, relevant ctx.state fields, ctx.deps if any, prior draft,
     critique issues, etc.
  2. Resolve model: ``getattr(ctx.deps, "model", None) or os.environ.get("GRAPHET_YAML_MODEL", "openai:gpt-5.4-nano")``
  3. ``result = await some_agent(model).run(prompt)``
  4. Write ``result.output`` fields into ``ctx.state``
- Bool gates (critique / validate used by loops): return bool from agent output
  (``.approved`` or ``.valid``)
- finish: return the output_model instance from state
- Pure code steps (skip_kb, set a flag, simple reduce, finalize) may be short
  Python without agents — no fake agents for trivial work
- Prefer relative imports: ``from .ai_agents import ...``, ``from .models import ...``

## Which steps get Agents?

USE an Agent when the step needs language understanding or generation:
- extract, classify, draft, revise, critique, summarize, plan, repair (text),
  score, rewrite, answer, research-style workers, etc.

USE pure code when:
- finish / finalize packing output
- skip_kb / no-op branch
- setting flags, counters, simple arithmetic
- join reducer that only merges dict fields without LLM
- orchestrator that only splits a fixed list (unless brief says plan with LLM)

If unsure and the name is a domain verb, prefer an Agent with a clear prompt.

## Knowledge steps — KnowledgeAgentFactory (any domain)

Steps that load business knowledge (policies, pricing, FAQs, catalogs, locations)
must NOT invent a custom retrieval agent. Use the shared factory:

```python
from graphet_ext.knowledge.agent import KnowledgeAgentFactory

@register
async def knowledge_enricher(ctx) -> None:
    model = _resolve_model(getattr(ctx.deps, "model", None))
    kb_root = getattr(ctx.deps, "kb_root", None) or os.environ.get("GRAPHET_KB_ROOT", "kb")
    query = ...  # from inputs + prior state
    result = await KnowledgeAgentFactory.from_kb_root(kb_root, model=model).enrich(query)
    ctx.state.kb_context = result.knowledge_snippets
```

- Domain packs live under ``kb/<pack>/`` (OKF markdown) — not email-specific.
- Single pack: ``KnowledgeAgentFactory.okf("kb/pricing", model=model)``
- SQLite FTS: ``KnowledgeAgentFactory.sqlite("data/kb.sqlite", model=model)``
- Name patterns: knowledge_*, load_kb, fetch_kb, enrich_kb, *_knowledge*

## Calculation steps — CodeExecutionTool (CRITICAL)

When a step performs calculations (pricing, estimates, cost breakdowns, math,
any numerical computation), it MUST use pydantic-ai's ``CodeExecutionTool``.

The agent writes and executes Python code in a sandbox — this is NOT text
generation. The LLM generates code; the sandbox runs it; structured results
come back.

### In ai_agents.py

```python
from pydantic_ai.capabilities import NativeTool
from pydantic_ai.native_tools import CodeExecutionTool

class CalcOut(BaseModel):
    result: str = Field(description="Numerical result with units")
    formula: str = Field(description="Formula or method used")
    explanation: str = Field(description="Step-by-step explanation")

@lru_cache(maxsize=8)
def calculate_agent(model: str) -> Agent[None, CalcOut]:
    return Agent(
        model, output_type=CalcOut,
        system_prompt=CALCULATE_INSTRUCTIONS,
        capabilities=[NativeTool(CodeExecutionTool())],
    )
```

### In functions.py

```python
@register
async def calculate(ctx) -> None:
    model = _resolve_model(getattr(ctx.deps, "model", None))
    prompt = (
        f"Perform the following calculation. Write and execute Python code.\n\n"
        f"Task: calculate based on intent={ctx.state.intent}\n"
        f"Context: {ctx.state.draft or ctx.state.note or ''}"
    )
    result = await calculate_agent(model).run(prompt)
    ctx.state.calc_result = result.output.result
```

### Which functions trigger CodeExecutionTool

Any function name containing: calculat, calc, pricing, estimate, cost, compute.
The scaffold detects these and automatically adds ``capabilities=[NativeTool(CodeExecutionTool())]``.

### Model requirement

CodeExecutionTool is supported by: openai-responses, anthropic, google, bedrock, xai.
For OpenAI, use the Responses API prefix: ``openai-responses:gpt-5.4-nano``
(not ``openai:`` which is Chat Completions and does not support code execution).

## Context to pass into agents (critical)

Always pass everything the agent needs to do the job well:
- raw input text / email / ticket body
- fields already extracted on state
- draft + critique issues for revise
- knowledge snippets if state has them
- business constraints from deps (limits, company name) when deps_model exists

Do not call agents with empty prompts.

## Style

- Valid Python 3.13+
- Type hints where natural
- snake_case functions matching YAML exactly
- No external path references, no "see example" pointers
- Complete file contents only (import to last line)
"""


class ScaffoldOut(BaseModel):
    """LLM output: three Python modules for a workflow package."""

    models_py: str = Field(description="Complete models.py source")
    ai_agents_py: str = Field(description="Complete ai_agents.py source")
    functions_py: str = Field(description="Complete functions.py source")
    notes: str = ""


@dataclass
class ScaffoldAgentResult:
    scaffold: ScaffoldFiles
    valid: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    model: str | None = None


def _basic_py_check(name: str, src: str) -> list[str]:
    errs: list[str] = []
    if not src.strip():
        errs.append(f"{name}: empty")
        return errs
    if "```" in src:
        errs.append(f"{name}: still has markdown fences")
    if "TODO: implement" in src and name == "functions_py":
        errs.append(f"{name}: still has TODO: implement (fill LLM steps)")
    return errs


def validate_scaffold_modules(
    *,
    models_py: str,
    ai_agents_py: str,
    functions_py: str,
    yaml_text: str,
) -> list[str]:
    """Light structural checks (no exec of untrusted code)."""
    errors: list[str] = []
    for label, src in (
        ("models_py", models_py),
        ("ai_agents_py", ai_agents_py),
        ("functions_py", functions_py),
    ):
        errors.extend(_basic_py_check(label, src))

    if "Agent(" not in ai_agents_py and "Agent[" not in ai_agents_py:
        errors.append("ai_agents_py: expected pydantic-ai Agent definitions")
    if "system_prompt" not in ai_agents_py and "INSTRUCTIONS" not in ai_agents_py:
        errors.append("ai_agents_py: expected system prompts / instructions")
    if "@register" not in functions_py:
        errors.append("functions_py: expected @register step functions")
    if "register_model" not in models_py:
        errors.append("models_py: expected @register_model")

    ok, yaml_errs, data = validate_workflow_yaml(yaml_text)
    if not ok:
        errors.extend(f"yaml: {e}" for e in yaml_errs)
        return errors

    fns, _ = collect_stubs(data)
    for fn in fns:
        if f"def {fn}" not in functions_py:
            errors.append(f"functions_py: missing def {fn}")

    return errors


def _default_run_py(data: dict[str, Any]) -> str:
    inp = str(data.get("input_model") or "AppInput")
    name = str(data.get("name") or "workflow")
    return _generate_run_py(inp, workflow_name=name, note="needs OPENAI_API_KEY for LLM steps")


@lru_cache(maxsize=8)
def scaffold_agent(model: str = SCAFFOLD_DEFAULT_MODEL):
    from pydantic_ai import Agent

    return Agent(
        model,
        output_type=ScaffoldOut,
        system_prompt=_SCAFFOLD_KNOWLEDGE.strip(),
    )


class ScaffoldAgentAuthor:
    """YAML (+ brief) → models / ai_agents / functions with real Agent instructions."""

    def __init__(self, *, model: str | None = None) -> None:
        self.model = model or SCAFFOLD_DEFAULT_MODEL

    async def generate(
        self,
        yaml_text: str,
        *,
        brief: str = "",
        package_name: str | None = None,
    ) -> ScaffoldAgentResult:
        ok, yaml_errs, data = validate_workflow_yaml(yaml_text)
        if not ok or data is None:
            try:
                plain = scaffold_from_yaml(yaml_text, package_name=package_name)
            except ValueError:
                plain = ScaffoldFiles(
                    workflow_yaml=yaml_text,
                    models_py='"""No scaffold section — cannot generate."""\n',
                    functions_py='"""No scaffold section — cannot generate."""\n',
                    run_py=_generate_run_py("AppInput", workflow_name=package_name or "workflow"),
                    main_py=_generate_main_py(package_name or "workflow"),
                    dunder_main_py=_generate_dunder_main_py(package_name or "workflow"),
                )
            return ScaffoldAgentResult(
                scaffold=plain,
                valid=False,
                errors=yaml_errs or ["invalid YAML"],
                model=self.model,
            )

        fns, models = collect_stubs(data)
        name = str(data.get("name") or package_name or "workflow")
        prompt = (
            f"Workflow name: {name}\n"
            f"Brief (domain intent):\n{(brief or '(none — infer from YAML)').strip()}\n\n"
            f"Registered function names that MUST exist in functions_py:\n"
            f"  {', '.join(fns) or '(none)'}\n"
            f"Model type names from YAML:\n"
            f"  {', '.join(models)}\n\n"
            f"Complete workflow YAML:\n```yaml\n{yaml_text.strip()}\n```\n\n"
            "Generate models_py, ai_agents_py, and functions_py as described.\n"
            "Wire every LLM step to an Agent with a full system prompt and pass all needed context.\n"
        )
        out = (await scaffold_agent(self.model).run(prompt)).output
        models_py = _strip_fences(out.models_py, lang="python")
        ai_agents_py = _strip_fences(out.ai_agents_py, lang="python")
        functions_py = _strip_fences(out.functions_py, lang="python")

        errors = validate_scaffold_modules(
            models_py=models_py,
            ai_agents_py=ai_agents_py,
            functions_py=functions_py,
            yaml_text=yaml_text,
        )
        warnings: list[str] = []
        if out.notes:
            warnings.append(out.notes)

        scaffold = ScaffoldFiles(
            workflow_yaml=yaml_text if yaml_text.endswith("\n") else yaml_text + "\n",
            models_py=models_py,
            functions_py=functions_py,
            run_py=_default_run_py(data),
            main_py=_generate_main_py(name),
            dunder_main_py=_generate_dunder_main_py(name),
            workflow_name=name,
            ai_agents_py=ai_agents_py,
        )
        return ScaffoldAgentResult(
            scaffold=scaffold,
            valid=not errors,
            errors=errors,
            warnings=warnings,
            model=self.model,
        )

    async def generate_from_result(
        self, result: YamlCreateResult, *, brief: str = ""
    ) -> ScaffoldAgentResult:
        return await self.generate(
            result.yaml_text, brief=brief, package_name=result.name
        )


def write_agent_scaffold(
    result: ScaffoldAgentResult,
    out_dir: str | Path,
    *,
    overwrite: bool = False,
    only_if_valid: bool = False,
) -> list[Path]:
    if only_if_valid and not result.valid:
        raise ValueError("invalid scaffold: " + "; ".join(result.errors))
    return write_scaffold(result.scaffold, out_dir, overwrite=overwrite)
