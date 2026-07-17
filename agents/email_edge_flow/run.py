"""Compile and run generated workflow. (needs OPENAI_API_KEY for LLM steps)"""
from __future__ import annotations

import asyncio
from pathlib import Path

from graphet import WorkflowCompiler, WorkflowEngine
from graphet.persistence import FilePersistence
from graphet.specs import load_workflow_spec
from graphet_ext import load_env

from agents.email_edge_flow import functions  # noqa: F401  — registers @register functions
from agents.email_edge_flow.models import AppInput  # noqa: E402

SPEC = Path(__file__).resolve().parent.parent / "agents" / "email_edge_flow.yaml"


async def main() -> None:
    load_env()
    flow = WorkflowCompiler().compile(load_workflow_spec(SPEC))
    result = await WorkflowEngine(FilePersistence(Path("runs").resolve())).run(
        flow, input=AppInput()
    )
    print(result)


if __name__ == "__main__":
    asyncio.run(main())
