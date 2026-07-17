"""LLM-powered scaffold pipeline — brief → complete workflow package.

Defines a graphet ``LLMFlow`` with 4 steps (parse → design → generate → review)
and a route-based revision loop.  Each step calls a pydantic-ai agent.
"""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphet import LLMFlow
from pydantic import BaseModel

from graphet_ext.workflow.codegen import ScaffoldFiles
from graphet_ext.workflow.yaml_creator import DEFAULT_MODEL


@dataclass
class AgentSpec:
    """Metadata for a single agent step in the workflow."""

    name: str = ""  # snake_case function name
    system_prompt: str = ""  # Full agent system prompt
    output_type: str = ""  # PascalCase output model name
    output_fields: dict[str, str] = field(default_factory=dict)
    reads: list[str] = field(default_factory=list)
    writes: list[str] = field(default_factory=list)


@dataclass
class BriefAnalysis:
    """Structured workflow design extracted from a freeform brief."""

    workflow_name: str = ""  # snake_case workflow name
    description: str = ""
    pattern: str = "linear"  # linear, route, draft_critique_revise, extract_validate_repair, loop
    agents: list[str] = field(default_factory=list)  # Agent function names
    agent_specs: list[AgentSpec] = field(default_factory=list)
    state_fields: dict[str, str] = field(default_factory=dict)
    input_model: str = "AppInput"
    output_model: str = "AppResult"
    edges: list[dict[str, str]] = field(default_factory=list)
    notes: str = ""


_BRIEF_INSTRUCTIONS = """\
You are a workflow analyst. Given a freeform brief (which may be a client \
transcription, meeting notes, or informal description), extract a structured \
workflow design.

Output a BriefAnalysis with:

1. **workflow_name**: snake_case name derived from the domain.
2. **description**: one-sentence summary.
3. **pattern**: one of "linear", "route", "draft_critique_revise", \
"extract_validate_repair", "loop".
4. **agents**: list of snake_case function names for each LLM step.
5. **agent_specs**: for each agent provide name, system_prompt, output_type, \
output_fields (dict[str, str]), reads (list[str]), writes (list[str]).
   - reads: use "text" for raw input, or state field names.
   - writes: state field names the agent populates.
6. **state_fields**: dict of field_name -> type for all state fields.
7. **input_model**: PascalCase input model name (default "AppInput").
8. **output_model**: PascalCase output model name (default "AppResult").
9. **edges**: list of {"from": "...", "to": "..."} workflow graph edges.
   Use "start" and "end" as terminals.
10. **notes**: any assumptions or ambiguities.

Rules:
- 3-8 agents preferred.
- Every agent MUST have system_prompt, reads, and writes.
- Route selector fields appear in state_fields.
- No markdown fences. Output raw JSON-like structure.
"""


_brief_agent_cache: dict[int, Any] = {}


def _parser_agent(model: str | Any) -> Any:
    """Create (or reuse) the brief-parser agent."""
    from pydantic_ai import Agent

    key = id(model) if not isinstance(model, str) else model
    if key not in _brief_agent_cache:
        _brief_agent_cache[key] = Agent(model, output_type=BriefAnalysis, system_prompt=_BRIEF_INSTRUCTIONS)
    return _brief_agent_cache[key]


class BriefParserAuthor:
    """Parse freeform briefs into structured ``BriefAnalysis``."""

    def __init__(self, model: str | Any | None = None):
        self.model = model or DEFAULT_MODEL

    def parse(self, brief: str) -> BriefAnalysis:
        if not brief or not brief.strip():
            raise ValueError("Brief must not be empty")

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        coro = _parser_agent(self.model).run(brief.strip())
        if loop and loop.is_running():
            raise RuntimeError(
                "parse() cannot be called from within a running event loop. "
                "Use 'await parse_async()' or run in a thread."
            )
        return asyncio.run(coro).output

    async def parse_async(self, brief: str) -> BriefAnalysis:
        if not brief or not brief.strip():
            raise ValueError("Brief must not be empty")
        result = await _parser_agent(self.model).run(brief.strip())
        return result.output


# ── Typed state ────────────────────────────────────────────────────────


@dataclass
class ScaffoldState:
    """State flowing through the scaffold pipeline LLMFlow."""

    # Input
    brief: str = ""
    package_name: str | None = None

    # Step 1: brief analysis
    analysis: BriefAnalysis | None = None

    # Step 2: YAML
    workflow_yaml: str = ""

    # Step 3: generated code
    functions_py: str = ""
    models_py: str = ""
    ai_agents_py: str = ""
    run_py: str = ""
    main_py: str = ""
    dunder_main_py: str = ""

    # Step 4: review
    review_ok: bool = False
    review_issues: list[str] = field(default_factory=list)
    review_action: str = "accept"  # "accept" | "revise"
    generation_count: int = 0


@dataclass
class ScaffoldPipelineResult:
    """Result returned by ``ScaffoldPipeline.run()``."""

    scaffold: ScaffoldFiles
    valid: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    model: str | None = None
    review_iterations: int = 0
    run_dir: str | None = None
    events: list[dict[str, Any]] = field(default_factory=list)


# ── Helpers ────────────────────────────────────────────────────────────


def _resolve_model(ctx: Any) -> str | Any:
    """Resolve LLM model from deps or env.  Returns string or model object."""
    return (
        getattr(getattr(ctx, "deps", None), "model", None)
        or os.environ.get("GRAPHET_YAML_MODEL", "openai:gpt-5.4-nano")
    )


# ── Step functions ─────────────────────────────────────────────────────


async def _parse_brief_step(ctx: Any) -> None:
    """Step 1: Parse freeform brief → structured BriefAnalysis."""
    state: ScaffoldState = ctx.state
    model = _resolve_model(ctx)
    author = BriefParserAuthor(model=model)
    state.analysis = await author.parse_async(state.brief)


async def _design_workflow_step(ctx: Any) -> None:
    """Step 2: BriefAnalysis → workflow YAML with scaffold section."""
    state: ScaffoldState = ctx.state
    if not state.analysis:
        state.review_issues = ["No brief analysis available"]
        state.review_action = "accept"
        return

    a = state.analysis
    brief_text = (
        f"Workflow: {a.workflow_name}\n"
        f"Pattern: {a.pattern}\n"
        f"Description: {a.description}\n"
        f"Agents: {', '.join(a.agents)}\n"
        f"State fields: {a.state_fields}\n"
        f"Input: {a.input_model}  Output: {a.output_model}\n"
        f"Edges: {a.edges}\n"
    )
    if a.agent_specs:
        brief_text += "Agent details:\n"
        for spec in a.agent_specs:
            brief_text += (
                f"  - {spec.name}: output_type={spec.output_type}, "
                f"reads={spec.reads}, writes={spec.writes}\n"
            )
    if a.notes:
        brief_text += f"Notes: {a.notes}\n"

    from graphet_ext.workflow.yaml_creator import YamlWorkflowAuthor

    author = YamlWorkflowAuthor(model=_resolve_model(ctx))
    result = await author.create(brief_text, name=a.workflow_name)
    if result.valid:
        state.workflow_yaml = result.yaml_text
    else:
        state.review_issues = result.errors
        state.review_action = "accept"


async def _generate_code_step(ctx: Any) -> None:
    """Step 3: workflow YAML → Python code (models, functions, ai_agents)."""
    state: ScaffoldState = ctx.state
    if not state.workflow_yaml:
        state.review_issues = ["No workflow YAML available"]
        state.review_action = "accept"
        return

    from graphet_ext.workflow.codegen import ScaffoldAgentAuthor

    author = ScaffoldAgentAuthor(model=_resolve_model(ctx))
    result = await author.generate(state.workflow_yaml, brief=state.brief)
    if result.valid:
        state.functions_py = result.scaffold.functions_py
        state.models_py = result.scaffold.models_py
        state.ai_agents_py = result.scaffold.ai_agents_py or ""
        state.run_py = result.scaffold.run_py
        state.main_py = result.scaffold.main_py
        state.dunder_main_py = result.scaffold.dunder_main_py
        state.review_ok = False
    else:
        state.review_issues = result.errors
        state.review_action = "accept"

    state.generation_count += 1


async def _review_code_step(ctx: Any) -> None:
    """Step 4: Review generated code → accept or revise.

    Includes structural review, **compile verify** of workflow YAML (B6),
    and optional LLM semantic review when structure is clean.
    """
    state: ScaffoldState = ctx.state

    if not state.functions_py and not state.workflow_yaml:
        state.review_ok = True
        state.review_action = "accept"
        return

    # Deterministic structural review first
    issues: list[str] = []
    if state.functions_py and state.models_py:
        from graphet_ext.workflow.scaffold_review import review_scaffold

        r = review_scaffold(
            state.workflow_yaml,
            state.functions_py,
            state.models_py,
            state.ai_agents_py or None,
        )
        issues = [f"[{i.severity}] {i.message}" for i in r.errors]

    # B6: compile-verify YAML so bad graphs trigger revise
    if state.workflow_yaml:
        from graphet_ext.workflow.scaffold_verify_loop import merge_verify_into_issues

        issues = merge_verify_into_issues(issues, state.workflow_yaml)

    # If clean, run LLM semantic review
    if not issues:
        issues = await _llm_review(state, _resolve_model(ctx))

    state.review_issues = issues

    from graphet_ext.workflow.scaffold_verify_loop import should_revise

    if not issues:
        state.review_ok = True
        state.review_action = "accept"
    elif should_revise(issues, generation_count=state.generation_count, max_generations=2):
        state.review_ok = False
        state.review_action = "revise"
    else:
        state.review_ok = False
        state.review_action = "accept"  # exhausted or accept-with-issues


async def _llm_review(state: ScaffoldState, model: str | Any) -> list[str]:
    """LLM semantic review of generated code against the brief."""
    from pydantic_ai import Agent
    from pydantic import BaseModel

    class ReviewOut(BaseModel):
        issues: list[str] = []
        ok: bool = True

    prompt = (
        f"Brief:\n{state.brief}\n\n"
        f"Workflow YAML:\n{state.workflow_yaml}\n\n"
        f"functions.py:\n{state.functions_py}\n\n"
        f"models.py:\n{state.models_py}\n\n"
        "Check if the generated code correctly implements the brief. "
        "Verify: agents match intent, prompts are correct, state wiring makes sense. "
        "Return issues list (empty = clean)."
    )
    agent = Agent(
        model,
        output_type=ReviewOut,
        system_prompt="You are a code reviewer. Check if generated workflow code matches the brief. Return empty issues list if clean.",
    )
    result = await agent.run(prompt)
    return result.output.issues


# ── LLMFlow definition ────────────────────────────────────────────────


def build_scaffold_flow() -> LLMFlow:
    """Build the scaffold pipeline as a graphet LLMFlow.

    Graph::

        start → parse_brief → design_workflow → generate_code → review_code → route
                                                                              ├─revise→ generate_code
                                                                              └─accept→ end
    """
    flow = LLMFlow(
        name="scaffold_pipeline",
        state_type=ScaffoldState,
        input_type=str,
        output_type=ScaffoldFiles,
    )

    @flow.step(name="parse_brief", timeout=60.0, retries=1)
    async def parse_brief(ctx: Any) -> None:
        await _parse_brief_step(ctx)

    @flow.step(name="design_workflow", timeout=90.0, retries=1)
    async def design_workflow(ctx: Any) -> None:
        await _design_workflow_step(ctx)

    @flow.step(name="generate_code", timeout=120.0, retries=1)
    async def generate_code(ctx: Any) -> None:
        await _generate_code_step(ctx)

    @flow.step(name="review_code", timeout=60.0, retries=0)
    async def review_code(ctx: Any) -> None:
        await _review_code_step(ctx)

    flow.route(
        name="review_route",
        selector="state.review_action",
        routes={"revise": "generate_code", "accept": "end"},
        fallback="end",
    )

    flow.add_edges([
        ("start", "parse_brief"),
        ("parse_brief", "design_workflow"),
        ("design_workflow", "generate_code"),
        ("generate_code", "review_code"),
        ("review_code", "review_route"),
    ])

    return flow


# ── Public API ─────────────────────────────────────────────────────────


class ScaffoldPipeline:
    """High-level API: brief → ScaffoldFiles.

    Usage::

        pipeline = ScaffoldPipeline()
        result = pipeline.run("Build an email triage agent...")
        print(result.scaffold.functions_py)
    """

    def __init__(
        self,
        model: str | Any | None = None,
        *,
        deterministic: bool = False,
        runs_dir: str | Path | None = None,
    ):
        self.model = model
        self.deterministic = deterministic
        self.runs_dir = Path(runs_dir) if runs_dir else None

    def run(
        self, brief: str, *, package_name: str | None = None
    ) -> ScaffoldPipelineResult:
        if self.deterministic:
            return self._run_deterministic(brief, package_name)
        return self._run_llm(brief, package_name)

    def _run_deterministic(
        self, brief: str, package_name: str | None
    ) -> ScaffoldPipelineResult:
        """Fast path: use deterministic stubs (brief must be valid YAML)."""
        from graphet_ext.workflow.codegen import scaffold_from_yaml
        from graphet_ext.workflow.yaml_creator import validate_workflow_yaml

        ok, errors, data = validate_workflow_yaml(brief)
        if not ok or not data:
            return ScaffoldPipelineResult(
                scaffold=ScaffoldFiles(
                    workflow_yaml=brief, models_py="", functions_py="", run_py=""
                ),
                valid=False,
                errors=list(errors),
            )
        scaffold = scaffold_from_yaml(brief, package_name=package_name)
        return ScaffoldPipelineResult(scaffold=scaffold, valid=True)

    def _run_llm(
        self, brief: str, package_name: str | None
    ) -> ScaffoldPipelineResult:
        """Full LLM pipeline via graphet WorkflowEngine (full observability)."""
        from graphet.persistence.file import FilePersistence
        from graphet.runtime.engine import WorkflowEngine

        flow = build_scaffold_flow()

        @dataclass
        class Deps:
            model: str | Any | None = None

        deps = Deps(model=self.model)
        state = ScaffoldState(brief=brief, package_name=package_name)

        captured_events: list[dict[str, Any]] = []

        if self.runs_dir:
            scaffold_dir = self.runs_dir
            scaffold_dir.mkdir(parents=True, exist_ok=True)
            runs_base = scaffold_dir.parent if scaffold_dir.parent != scaffold_dir else scaffold_dir
        else:
            import tempfile
            scaffold_dir = Path(tempfile.mkdtemp(prefix="scaffold_"))
            runs_base = Path(tempfile.mkdtemp(prefix="scaffold_runs_"))
        persistence = FilePersistence(base_dir=runs_base)
        engine = WorkflowEngine(persistence)

        @engine.after_node
        def _capture_after_node(ctx: Any, node: Any, result: Any) -> None:
            captured_events.append({
                "type": "node.finished",
                "node": getattr(node, "name", str(node)),
                "payload": {"result": str(result)[:200] if result else None},
            })

        @engine.after_step
        def _capture_after_step(ctx: Any, node: Any, result: Any, error: Any) -> None:
            captured_events.append({
                "type": "step.finished",
                "node": getattr(node, "name", str(node)),
                "payload": {
                    "error": str(error)[:200] if error else None,
                },
            })

        @engine.before_node
        def _capture_before_node(ctx: Any, node: Any) -> None:
            captured_events.append({
                "type": "node.started",
                "node": getattr(node, "name", str(node)),
                "payload": {"type": getattr(node, "type", "step")},
            })

        asyncio.run(engine.run(flow, input=brief, deps=deps, initial_state=state))

        run_dir = str(runs_base) if runs_base.exists() else None

        scaffold = ScaffoldFiles(
            workflow_yaml=state.workflow_yaml or "",
            models_py=state.models_py or "",
            functions_py=state.functions_py or "",
            run_py=state.run_py or "",
            main_py=state.main_py or "",
            dunder_main_py=state.dunder_main_py or "",
            workflow_name=(
                state.analysis.workflow_name if state.analysis else "workflow"
            ),
            ai_agents_py=state.ai_agents_py or None,
        )

        return ScaffoldPipelineResult(
            scaffold=scaffold,
            valid=state.review_ok,
            errors=state.review_issues if not state.review_ok else [],
            model=str(self.model) if self.model else None,
            review_iterations=state.generation_count,
            run_dir=run_dir,
            events=captured_events,
        )
