"""graphet-ext — history, knowledge, context, workflow helpers."""

from graphet_ext.context.pack import build_context
from graphet_ext.context.thread import pack_contact_thread
from graphet_ext.env import load_env
from graphet_ext.history.policy import PolicyDecision, PolicySendPort, SendPolicy, evaluate_send_policy
from graphet_ext.history.send import HistoryLoggingSendPort, NoopSendPort, SendPort
from graphet_ext.history.sqlite import SqliteHistoryStore
from graphet_ext.history.types import HistoryBackend, HistoryItem
from graphet_ext.inbound import (
    InboundMessage,
    InboundResult,
    dispatch_inbound,
    parse_webhook,
)
from graphet_ext.history.smtp_send import SmtpSendPort
from graphet_ext.knowledge.author import (
    OkfBundleWriter,
    OkfDocProposal,
    OkfIngestPlan,
    author_and_apply,
)
from graphet_ext.knowledge.backends import OkfKnowledgeBackend, SqliteKnowledgeBackend
from graphet_ext.knowledge.hybrid import HybridKnowledge
from graphet_ext.knowledge.index_okf import (
    IndexResult,
    index_kb_root_to_sqlite,
    index_okf_to_sqlite,
)
from graphet_ext.knowledge.map import format_index_for_prompt, resolve_selection
from graphet_ext.knowledge.okf import OkfKnowledge
from graphet_ext.knowledge.types import KbChunk, KbIndexEntry, KnowledgeBackend
from graphet_ext.runtime import (
    AppDeps,
    ExtSettings,
    ModelRouter,
    RunReport,
    ToolRegistry,
    WaitingGate,
    build_app_deps,
    decide_gate,
    format_run_report,
    get_gate,
    inspect_run,
    last_run_id,
    link_interaction_run,
    list_inbox,
    list_waiting_gates,
    load_settings,
    resolve_step_model,
    resume_waiting_gate,
    run_id_from,
    step_meta,
)
from graphet_ext.workflow import patterns_lib
from graphet_ext.workflow.scaffold_verify_loop import verify_workflow_yaml
from graphet_ext.workflow.subflows import SubflowCatalog, register_builtin_subflows
from graphet_ext.workflow.codegen import ScaffoldAgentAuthor, write_agent_scaffold
from graphet_ext.workflow.codegen import scaffold_from_result, write_scaffold
from graphet_ext.workflow.yaml_creator import YamlWorkflowAuthor, validate_workflow_yaml

try:
    from graphet_ext.chat import ChatService, ChatTurn, serve_chat
except ImportError:  # pragma: no cover
    ChatService = None  # type: ignore[misc, assignment]
    ChatTurn = None  # type: ignore[misc, assignment]
    serve_chat = None  # type: ignore[misc, assignment]

try:
    from graphet_ext.knowledge.agent import (
        KnowledgeAgent,
        KnowledgeAgentFactory,
        KnowledgeEnrichment,
        MultiKnowledgeAgent,
        okf_agent,
    )
except ImportError:  # pragma: no cover
    KnowledgeAgent = None  # type: ignore[misc, assignment]
    KnowledgeAgentFactory = None  # type: ignore[misc, assignment]
    KnowledgeEnrichment = None  # type: ignore[misc, assignment]
    MultiKnowledgeAgent = None  # type: ignore[misc, assignment]
    okf_agent = None  # type: ignore[misc, assignment]

__all__ = [
    "load_env",
    "HistoryBackend",
    "HistoryItem",
    "SqliteHistoryStore",
    "SendPort",
    "NoopSendPort",
    "HistoryLoggingSendPort",
    "SendPolicy",
    "PolicyDecision",
    "PolicySendPort",
    "evaluate_send_policy",
    "InboundMessage",
    "InboundResult",
    "dispatch_inbound",
    "parse_webhook",
    "SmtpSendPort",
    "KbChunk",
    "KbIndexEntry",
    "KnowledgeBackend",
    "KnowledgeAgent",
    "KnowledgeAgentFactory",
    "KnowledgeEnrichment",
    "MultiKnowledgeAgent",
    "okf_agent",
    "OkfKnowledge",
    "OkfKnowledgeBackend",
    "SqliteKnowledgeBackend",
    "HybridKnowledge",
    "IndexResult",
    "index_okf_to_sqlite",
    "index_kb_root_to_sqlite",
    "OkfBundleWriter",
    "OkfDocProposal",
    "OkfIngestPlan",
    "author_and_apply",
    "format_index_for_prompt",
    "resolve_selection",
    "build_context",
    "pack_contact_thread",
    "run_id_from",
    "last_run_id",
    "link_interaction_run",
    "WaitingGate",
    "list_waiting_gates",
    "resume_waiting_gate",
    "list_inbox",
    "get_gate",
    "decide_gate",
    "RunReport",
    "inspect_run",
    "format_run_report",
    "AppDeps",
    "ExtSettings",
    "build_app_deps",
    "load_settings",
    "ModelRouter",
    "resolve_step_model",
    "step_meta",
    "ToolRegistry",
    "patterns_lib",
    "SubflowCatalog",
    "register_builtin_subflows",
    "verify_workflow_yaml",
    "YamlWorkflowAuthor",
    "validate_workflow_yaml",
    "scaffold_from_result",
    "write_scaffold",
    "ScaffoldAgentAuthor",
    "write_agent_scaffold",
    "ChatService",
    "ChatTurn",
    "serve_chat",
]

__version__ = "0.1.0a1"
