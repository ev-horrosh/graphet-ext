# Starter agent zoo

Copy-and-adapt **recipes** for graphet + graphet-ext. Specialize with your **knowledge packs** and **agent instructions** — not keyword lists or hard-coded file paths.

## Design principle

| Do | Don’t |
|----|--------|
| LLM agents with clear system prompts for language tasks | Keyword `if "hours" in text` routing |
| `KnowledgeAgentFactory.from_kb_root(kb_root)` for facts | `open("kb/hours/foo.md")` as the product path |
| Route on **agent-produced** fields (`needs_kb`, `quality`, `clarity`) | Brittle path/name coupling to the OKF tree |
| Same pattern as **email_edge_flow** | Heuristic-only demos that break when KB moves |

`kb/` (or `GRAPHET_KB_ROOT` / `deps.settings.kb_root`) can be reorganized freely; retrieval is **query → map → choose → get**.

## Chooser

| Starter | Use when | AI placement |
|---------|----------|--------------|
| **[email_edge_flow](email_edge_flow/)** | Live inbox triage (flagship) | extract, classify, KB agent, calc tool, draft, finalize |
| **[lead_quote](lead_quote/)** | Web lead needs $ ballpark | extract/repair agents, **KB agent** for rates, draft/revise agents, human_gate |
| **[doc_request](doc_request/)** | Hours / COI / policy / docs | classify agent → **KB agent** search → draft agent |
| **[support_escalate](support_escalate/)** | Cheap auto + human on hard cases | cheap agent (sets `quality`) → strong agent → human_gate |
| **[booking_request](booking_request/)** | Appointment-style messages | extract agent → **KB agent** (hours) → confirm/clarify agents |
| **[chat_kb](chat_kb/)** | Site chat widget / `/v1/chat` | **KB agent** → **code-exec calc** → grounded reply |

Sample packs for demos: `kb/starters/{hours,pricing,policy}/` (and/or your full `kb/`).

### Site chat (quick start)

```bash
# OPENAI_API_KEY in .env; point at packs (or use repo kb/)
uv run graphet-ext chat-serve --kb kb --port 8787
# open http://127.0.0.1:8787/  · embed: /widget.js · API: POST /v1/chat
```

## Layout

```text
agents/
  <name>.yaml
  <name>/
    models.py       # @register_model + pydantic agent outputs
    ai_agents.py    # Agent factories + system prompts
    functions.py    # @register steps: build prompt, run agent / KnowledgeAgent, write state
    fixtures/sample.json
```

## Run structure check

```bash
uv run pytest tests/test_starter_zoo.py -q
```

Needs `uv sync --extra ai` for package imports (pydantic-ai). Live runs need `OPENAI_API_KEY`.

## Extending

See **[tutorial §7](../docs/tutorials/starter-zoo.md#7-extending-a-simple-agent-what-to-change)** — add a step, wire a KnowledgeAgent, or insert another LLM agent without keyword hacks.

## Wire to ops

1. `graphet-ext init` / `doctor`  
2. Webhook → `parse_webhook` → `dispatch_inbound`  
3. `approvals-serve` for human gates  
4. `PolicySendPort` + `SmtpSendPort` for outbound  
