"""Stdlib HTTP server for chat API + embeddable widget."""

from __future__ import annotations

import json
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from graphet_ext.chat.service import ChatService
from graphet_ext.chat.widget import WIDGET_JS, demo_page_html


def _json_bytes(data: Any, status: int = 200) -> tuple[int, bytes, str]:
    body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
    return status, body, "application/json; charset=utf-8"


def make_handler(service: ChatService, *, cors_origin: str = "*") -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            # Quieter default; still useful
            sys_stderr = __import__("sys").stderr
            print(f"[chat] {self.address_string()} {fmt % args}", file=sys_stderr)

        def _cors(self) -> None:
            self.send_header("Access-Control-Allow-Origin", cors_origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self._cors()
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path.rstrip("/") or "/"
            if path in ("/", "/demo"):
                html = demo_page_html().encode("utf-8")
                self._send(200, html, "text/html; charset=utf-8")
                return
            if path == "/widget.js":
                body = WIDGET_JS.encode("utf-8")
                self._send(200, body, "application/javascript; charset=utf-8")
                return
            if path == "/health":
                st, body, ct = _json_bytes(
                    {
                        "ok": True,
                        "service": "graphet-ext-chat",
                        "kb_root": str(service.kb_root),
                    }
                )
                self._send(st, body, ct)
                return
            st, body, ct = _json_bytes({"error": "not found", "path": path}, 404)
            self._send(st, body, ct)

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path.rstrip("/") or "/"
            if path != "/v1/chat":
                st, body, ct = _json_bytes({"error": "not found"}, 404)
                self._send(st, body, ct)
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                st, body, ct = _json_bytes({"error": "invalid JSON"}, 400)
                self._send(st, body, ct)
                return
            if not isinstance(payload, dict):
                st, body, ct = _json_bytes({"error": "JSON object required"}, 400)
                self._send(st, body, ct)
                return
            message = payload.get("message") or payload.get("text") or ""
            session_id = payload.get("session_id") or payload.get("sessionId")
            try:
                turn = service.handle_turn_sync(
                    str(message),
                    session_id=str(session_id) if session_id else None,
                )
            except ValueError as exc:
                st, body, ct = _json_bytes({"error": str(exc)}, 400)
                self._send(st, body, ct)
                return
            except Exception as exc:
                traceback.print_exc()
                st, body, ct = _json_bytes(
                    {"error": "chat failed", "detail": str(exc)}, 500
                )
                self._send(st, body, ct)
                return
            st, body, ct = _json_bytes(
                {
                    "session_id": turn.session_id,
                    "reply": turn.reply,
                    "used_knowledge": turn.used_knowledge,
                    "used_calculation": turn.used_calculation,
                    "calculation_notes": getattr(turn, "calculation_notes", "") or "",
                    "run_id": turn.run_id,
                }
            )
            self._send(st, body, ct)

    return Handler


def serve_chat(
    *,
    host: str = "127.0.0.1",
    port: int = 8787,
    kb_root: str | Path = "kb",
    runs_dir: str | Path = "runs",
    model: str | None = None,
    db_path: str | Path | None = "data/chat.sqlite",
    service: ChatService | None = None,
) -> None:
    """Blocking chat server (stdlib ThreadingHTTPServer)."""
    svc = service or ChatService(
        kb_root=kb_root,
        runs_dir=runs_dir,
        model=model,
        db_path=db_path,
    )
    handler = make_handler(svc)
    server = ThreadingHTTPServer((host, port), handler)
    print(f"Chat UI   http://{host}:{port}/")
    print(f"API       POST http://{host}:{port}/v1/chat")
    print(f"Widget    http://{host}:{port}/widget.js")
    print(f"Health    http://{host}:{port}/health")
    print(f"kb_root   {Path(svc.kb_root).resolve()}")
    if svc.log is not None:
        print(f"chat db   {Path(svc.log.path).resolve()}")
    else:
        print("chat db   (disabled)")
    server.serve_forever()
