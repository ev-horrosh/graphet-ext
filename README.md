# graphet-ext

**Optional batteries for SMB apps on [graphet](https://github.com/ev-horrosh/graphet).**

| | |
|--|--|
| **graphet** | Workflow engine (graphs, `runs/`, human gates, YAML) |
| **graphet-ext** | History index, multi-domain knowledge, context pack, ops CLI, authoring helpers, starter agents |

## Install

```bash
# from repo root — uv only
uv sync --extra ai --extra dev
cp .env.example .env   # add OPENAI_API_KEY for live LLM
```

Python **3.13+**. Default model: `openai:gpt-5.4-nano` (override with `GRAPHET_YAML_MODEL`).

## Quick paths

### Site chat (KB-grounded widget)

```bash
# Point --kb at any knowledge packs directory (create your own or use a local kb/)
uv run graphet-ext chat-serve --kb path/to/kb --port 8787
# http://127.0.0.1:8787/  ·  POST /v1/chat  ·  embed /widget.js
uv run graphet-ext chat-log --questions   # data/chat.sqlite
```

### SMB ops CLI

```bash
uv run graphet-ext init .
uv run graphet-ext doctor
uv run graphet-ext kb-reindex --prune
uv run graphet-ext approvals-serve --port 8765
```

### Library sketch

```python
from graphet_ext import (
    SqliteHistoryStore,
    KnowledgeAgentFactory,
    build_context,
    patterns_lib as pl,
)

db = SqliteHistoryStore("data/app.db")
db.migrate()

# Any domain packs under a kb root directory
async def enrich(query: str) -> str:
    agent = KnowledgeAgentFactory.from_kb_root("path/to/kb", model="openai:gpt-5.4-nano")
    return (await agent.enrich(query)).knowledge_snippets
```

### Starter agents

Copy-adapt under `agents/`: `email_edge_flow`, `lead_quote`, `doc_request`,
`support_escalate`, `booking_request`, `chat_kb`.

```bash
uv run pytest tests/test_starter_zoo.py tests/test_chat_kb.py -q
```

## Layout (this version)

```text
src/graphet_ext/     # installable library
agents/              # starter workflow packages
tests/               # pytest suite (+ tests/fixtures for OKF)
data/                # local DBs only (gitignored)
runs/                # graphet run artifacts (gitignored)
pyproject.toml
uv.lock
```

Knowledge packs (`kb/`), longer docs, scripts, and examples stay **local-only** for now
(listed under “Deferred” in `.gitignore`) and can land in a later commit.

## Tests

```bash
uv sync --extra ai --extra dev
uv run pytest
```

Core tests use stubs / `tmp_path` / `tests/fixtures` — no live API key required for the suite.

## Pin

```text
graphet @ git+https://github.com/ev-horrosh/graphet.git@v0.1.0
```
