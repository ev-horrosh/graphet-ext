"""graphet workflow helpers: YAML author + codegen + LLM pipeline."""

from graphet_ext.workflow.patterns import yaml_author_system_prompt
from graphet_ext.workflow import patterns_lib
from graphet_ext.workflow.codegen import (
    ScaffoldAgentAuthor,
    ScaffoldAgentResult,
    ScaffoldFiles,
    scaffold_from_result,
    scaffold_from_yaml,
    write_agent_scaffold,
    write_scaffold,
)
from graphet_ext.workflow.scaffold_verify_loop import (
    merge_verify_into_issues,
    should_revise,
    verify_and_flag,
    verify_workflow_yaml,
)
from graphet_ext.workflow.subflows import SubflowCatalog, register_builtin_subflows
from graphet_ext.workflow.verify import VerifyResult, compile_generated_yaml, dry_run_generated_yaml
from graphet_ext.workflow.yaml_creator import (
    DEFAULT_MODEL,
    YamlCreateResult,
    YamlWorkflowAuthor,
    classify_fn,
    collect_stubs,
    derive_state_fields,
    route_selector_fields,
    validate_workflow_yaml,
)

# Lazy re-exports — these need pydantic_ai (optional dep)
try:
    from graphet_ext.workflow.scaffold_pipeline import (
        AgentSpec,
        BriefAnalysis,
        BriefParserAuthor,
        ScaffoldPipeline,
        ScaffoldPipelineResult,
        ScaffoldState,
        build_scaffold_flow,
    )
except ImportError:
    pass

try:
    from graphet_ext.workflow.yaml_creator import yaml_author_agent
except ImportError:
    pass

__all__ = [
    "DEFAULT_MODEL",
    "ScaffoldFiles",
    "SubflowCatalog",
    "VerifyResult",
    "YamlCreateResult",
    "YamlWorkflowAuthor",
    "classify_fn",
    "collect_stubs",
    "compile_generated_yaml",
    "derive_state_fields",
    "dry_run_generated_yaml",
    "merge_verify_into_issues",
    "patterns_lib",
    "register_builtin_subflows",
    "route_selector_fields",
    "scaffold_from_result",
    "scaffold_from_yaml",
    "should_revise",
    "validate_workflow_yaml",
    "verify_and_flag",
    "verify_workflow_yaml",
    "write_scaffold",
    "yaml_author_system_prompt",
    # Optional (need pydantic_ai)
    "AgentSpec",
    "BriefAnalysis",
    "BriefParserAuthor",
    "ScaffoldAgentAuthor",
    "ScaffoldAgentResult",
    "ScaffoldPipeline",
    "ScaffoldPipelineResult",
    "ScaffoldState",
    "build_scaffold_flow",
    "write_agent_scaffold",
    "yaml_author_agent",
]
