"""Minimal HTML approval inbox + HMAC magic-link tokens."""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import os
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from graphet_ext.runtime.approval import decide_gate, get_gate, list_inbox
from graphet_ext.runtime.gates import list_waiting_gates


def make_token(
    secret: str,
    *,
    workflow: str,
    run_id: str,
    node_name: str,
    decision: str,
) -> str:
    """HMAC token for approve/reject links."""
    msg = f"{workflow}|{run_id}|{node_name}|{decision}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def verify_token(
    secret: str,
    token: str,
    *,
    workflow: str,
    run_id: str,
    node_name: str,
    decision: str,
) -> bool:
    expected = make_token(
        secret, workflow=workflow, run_id=run_id, node_name=node_name, decision=decision
    )
    return hmac.compare_digest(expected, token or "")


def render_inbox_html(
    runs_dir: str | Path,
    *,
    base_path: str = "",
    secret: str | None = None,
    workflow: str | None = None,
) -> str:
    """Simple HTML list of waiting gates."""
    items = list_inbox(runs_dir, workflow=workflow)
    rows = []
    for it in items:
        wf, rid, node = it["workflow"], it["run_id"], it["node_name"]
        preview = html.escape(str(it.get("state_preview") or "")[:200])
        link = f"{base_path}/approvals/{wf}/{rid}/{node}"
        approve = reject = ""
        if secret:
            ta = make_token(secret, workflow=wf, run_id=rid, node_name=node, decision="approve")
            tr = make_token(secret, workflow=wf, run_id=rid, node_name=node, decision="reject")
            approve = f' <a href="{base_path}/decide/{wf}/{rid}/{node}?decision=approve&token={ta}">Approve</a>'
            reject = f' <a href="{base_path}/decide/{wf}/{rid}/{node}?decision=reject&token={tr}">Reject</a>'
        rows.append(
            f"<li><a href=\"{html.escape(link)}\"><code>{html.escape(it['key'])}</code></a>"
            f"{approve}{reject}<br/><small>{preview}</small></li>"
        )
    body = "\n".join(rows) if rows else "<p>No waiting approvals.</p>"
    return f"""<!doctype html>
<html><head><meta charset="utf-8"/><title>Approvals</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:52rem;margin:2rem auto;padding:0 1rem;}}
code{{background:#f4f4f4;padding:0.1rem 0.3rem;}}
li{{margin:0.75rem 0;}}
textarea{{width:100%;min-height:8rem;}}
button{{margin-right:0.5rem;padding:0.4rem 0.8rem;}}
</style></head>
<body>
<h1>Waiting approvals</h1>
<p>{len(items)} item(s)</p>
<ul>{body}</ul>
</body></html>"""


def render_gate_html(
    runs_dir: str | Path,
    workflow: str,
    run_id: str,
    node_name: str,
    *,
    base_path: str = "",
    secret: str | None = None,
) -> str:
    detail = get_gate(runs_dir, workflow, run_id, node_name)
    if detail is None:
        return "<!doctype html><html><body><h1>Not found</h1></body></html>"
    state = detail.get("state")
    state_json = html.escape(json.dumps(state, indent=2, default=str)[:8000])
    draft = ""
    if isinstance(state, dict):
        draft = str(state.get("draft") or state.get("draft_reply") or "")
    draft_esc = html.escape(draft)
    action = f"{base_path}/decide/{workflow}/{run_id}/{node_name}"
    token_a = token_r = ""
    if secret:
        token_a = make_token(secret, workflow=workflow, run_id=run_id, node_name=node_name, decision="approve")
        token_r = make_token(secret, workflow=workflow, run_id=run_id, node_name=node_name, decision="reject")
    return f"""<!doctype html>
<html><head><meta charset="utf-8"/><title>Approve {html.escape(node_name)}</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:52rem;margin:2rem auto;padding:0 1rem;}}
pre{{background:#f6f6f6;padding:1rem;overflow:auto;}}
textarea{{width:100%;min-height:10rem;font-family:inherit;}}
button{{margin:0.5rem 0.5rem 0 0;padding:0.5rem 1rem;}}
</style></head>
<body>
<p><a href="{base_path}/">← Inbox</a></p>
<h1>{html.escape(workflow)} / {html.escape(run_id)}</h1>
<p>Node: <code>{html.escape(node_name)}</code> · status: <code>{html.escape(str(detail.get('status')))}</code></p>
<h2>Draft</h2>
<form method="POST" action="{html.escape(action)}">
<textarea name="edited_draft">{draft_esc}</textarea>
<p>
<button name="decision" value="approve" type="submit">Approve</button>
<button name="decision" value="reject" type="submit">Reject</button>
</p>
<input type="hidden" name="token_approve" value="{html.escape(token_a)}"/>
<input type="hidden" name="token_reject" value="{html.escape(token_r)}"/>
</form>
<details><summary>Raw state</summary><pre>{state_json}</pre></details>
</body></html>"""


@dataclass
class ApprovalServerConfig:
    runs_dir: Path
    secret: str = ""
    host: str = "127.0.0.1"
    port: int = 8765
    engine: Any = None
    flow: Any = None
    deps: Any = None
    require_token: bool = False


def make_handler(cfg: ApprovalServerConfig) -> type[BaseHTTPRequestHandler]:
    """Build a BaseHTTPRequestHandler class bound to *cfg*."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            pass  # quieter

        def _send(self, code: int, body: str, content_type: str = "text/html; charset=utf-8") -> None:
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = parse_qs(parsed.query)

            if path == "/":
                self._send(
                    200,
                    render_inbox_html(
                        cfg.runs_dir,
                        secret=cfg.secret or None,
                    ),
                )
                return

            parts = [p for p in path.split("/") if p]
            # /approvals/{wf}/{run}/{node}
            if len(parts) == 4 and parts[0] == "approvals":
                _, wf, rid, node = parts
                self._send(
                    200,
                    render_gate_html(
                        cfg.runs_dir, wf, rid, node, secret=cfg.secret or None
                    ),
                )
                return

            # /decide/{wf}/{run}/{node}?decision=&token=
            if len(parts) == 4 and parts[0] == "decide":
                _, wf, rid, node = parts
                decision = (qs.get("decision") or ["approve"])[0]
                token = (qs.get("token") or [""])[0]
                self._handle_decide(wf, rid, node, decision, token, edited_draft=None)
                return

            self._send(404, "<h1>Not found</h1>")

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) != 4 or parts[0] != "decide":
                self._send(404, "<h1>Not found</h1>")
                return
            _, wf, rid, node = parts
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8") if length else ""
            form = parse_qs(raw, keep_blank_values=True)
            decision = (form.get("decision") or ["approve"])[0]
            edited = (form.get("edited_draft") or [None])[0]
            token = ""
            if decision == "approve":
                token = (form.get("token_approve") or [""])[0]
            else:
                token = (form.get("token_reject") or [""])[0]
            self._handle_decide(wf, rid, node, decision, token, edited_draft=edited)

        def _handle_decide(
            self,
            wf: str,
            rid: str,
            node: str,
            decision: str,
            token: str,
            edited_draft: str | None,
        ) -> None:
            if cfg.require_token or cfg.secret:
                if not cfg.secret or not verify_token(
                    cfg.secret,
                    token,
                    workflow=wf,
                    run_id=rid,
                    node_name=node,
                    decision=decision,
                ):
                    self._send(403, "<h1>Invalid or missing token</h1>")
                    return

            if cfg.engine is None or cfg.flow is None:
                self._send(
                    200,
                    f"<h1>Decision recorded (dry)</h1>"
                    f"<p>{html.escape(decision)} for {html.escape(wf)}/{html.escape(rid)}/{html.escape(node)}</p>"
                    f"<p>No engine configured — wire engine+flow for real resume.</p>"
                    f"<p><a href='/'>Inbox</a></p>",
                )
                return

            edited_state = None
            if edited_draft is not None:
                detail = get_gate(cfg.runs_dir, wf, rid, node) or {}
                st = detail.get("state")
                if isinstance(st, dict):
                    edited_state = dict(st)
                    if "draft" in edited_state or "draft" not in edited_state:
                        edited_state["draft"] = edited_draft
                    if "draft_reply" in st:
                        edited_state["draft_reply"] = edited_draft
                else:
                    edited_state = {"draft": edited_draft}

            import asyncio

            async def _run() -> dict[str, Any]:
                return await decide_gate(
                    cfg.engine,
                    cfg.flow,
                    cfg.runs_dir,
                    workflow=wf,
                    run_id=rid,
                    node_name=node,
                    decision=decision,  # type: ignore[arg-type]
                    edited_state=edited_state,
                    deps=cfg.deps,
                )

            try:
                out = asyncio.run(_run())
            except Exception as exc:
                self._send(500, f"<h1>Error</h1><pre>{html.escape(str(exc))}</pre>")
                return

            ok = out.get("ok")
            self._send(
                200 if ok else 400,
                f"<h1>{'OK' if ok else 'Failed'}</h1>"
                f"<pre>{html.escape(json.dumps(out, indent=2, default=str))}</pre>"
                f"<p><a href='/'>Inbox</a></p>",
            )

    return Handler


def serve_approvals(
    runs_dir: str | Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    secret: str | None = None,
    engine: Any = None,
    flow: Any = None,
    deps: Any = None,
    require_token: bool = False,
) -> None:
    """Blocking HTTP server for the approval inbox (stdlib only)."""
    cfg = ApprovalServerConfig(
        runs_dir=Path(runs_dir),
        secret=secret or os.environ.get("GRAPHET_APPROVAL_SECRET") or "",
        host=host,
        port=port,
        engine=engine,
        flow=flow,
        deps=deps,
        require_token=require_token or bool(secret or os.environ.get("GRAPHET_APPROVAL_SECRET")),
    )
    handler = make_handler(cfg)
    server = ThreadingHTTPServer((host, port), handler)
    print(f"Approval UI http://{host}:{port}/  (runs_dir={cfg.runs_dir})")
    server.serve_forever()
