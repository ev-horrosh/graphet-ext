"""CLI: graphet-ext doctor | init | kb-reindex | runs-inspect | …"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path


def _cmd_doctor(args: argparse.Namespace) -> int:
    from graphet_ext.env import load_env
    from graphet_ext.ops.doctor import run_doctor

    load_env()
    report = run_doctor(root=args.root, require_openai=args.require_openai)
    print(report.format())
    return 0 if report.ok else 1


def _cmd_init(args: argparse.Namespace) -> int:
    from graphet_ext.ops.init_project import init_project

    result = init_project(args.root, force=args.force, with_sample_kb=not args.no_kb)
    print(f"init → {result.root}")
    for c in result.created:
        print(f"  + {c}")
    for s in result.skipped:
        print(f"  = {s} (exists)")
    print("Next: cp .env.example .env && uv run graphet-ext doctor")
    return 0


def _cmd_kb_reindex(args: argparse.Namespace) -> int:
    from graphet_ext.knowledge.index_okf import index_kb_root_to_sqlite, index_okf_to_sqlite

    kb = Path(args.kb)
    db = Path(args.db)
    if args.pack:
        r = index_okf_to_sqlite(kb / args.pack if (kb / args.pack).is_dir() else kb, db, prune=args.prune)
    else:
        r = index_kb_root_to_sqlite(kb, db, prune=args.prune)
    print(f"upserted={r.upserted} pruned={r.pruned} errors={len(r.errors)}")
    for e in r.errors[:20]:
        print(f"  ! {e}")
    return 0 if not r.errors else 1


def _cmd_runs_inspect(args: argparse.Namespace) -> int:
    from graphet_ext.history.sqlite import SqliteHistoryStore
    from graphet_ext.runtime.inspect import format_run_report, inspect_run

    store = None
    if args.db:
        store = SqliteHistoryStore(args.db)
        store.migrate()
    report = inspect_run(args.runs, args.workflow, args.run_id, store=store)
    print(format_run_report(report))
    return 0 if not report.error else 1


def _cmd_gates_digest(args: argparse.Namespace) -> int:
    from graphet_ext.env import load_env
    from graphet_ext.ops.digest import format_gates_digest, send_gates_digest

    load_env()
    dig = format_gates_digest(args.runs, workflow=args.workflow, base_url=args.base_url)
    print(dig.body)
    if args.to:
        from graphet_ext.history.send import NoopSendPort
        from graphet_ext.history.smtp_send import SmtpSendPort

        if args.smtp:
            send = SmtpSendPort.from_env()
        else:
            send = NoopSendPort()
        receipt = asyncio.run(
            send_gates_digest(
                args.runs,
                send,
                to=args.to,
                workflow=args.workflow,
                base_url=args.base_url,
            )
        )
        print("sent:", receipt.receipt)
    return 0


def _cmd_runs_gc(args: argparse.Namespace) -> int:
    from graphet_ext.ops.retention import gc_runs

    result = gc_runs(
        args.runs,
        days=args.days,
        dry_run=not args.execute,
        workflow=args.workflow,
    )
    print(f"kept={result.kept} remove={len(result.removed)} dry_run={not args.execute}")
    for r in result.removed[:50]:
        print(f"  - {r}")
    for e in result.errors:
        print(f"  ! {e}")
    return 0 if not result.errors else 1


def _cmd_approvals_serve(args: argparse.Namespace) -> int:
    from graphet_ext.env import load_env
    from graphet_ext.runtime.approval_ui import serve_approvals

    load_env()
    serve_approvals(
        args.runs,
        host=args.host,
        port=args.port,
        secret=args.secret,
        require_token=args.require_token,
    )
    return 0


def _cmd_chat_serve(args: argparse.Namespace) -> int:
    from graphet_ext.chat.server import serve_chat
    from graphet_ext.env import load_env

    load_env()
    model = args.model or None
    db = None if args.no_db else args.db
    serve_chat(
        host=args.host,
        port=args.port,
        kb_root=args.kb,
        runs_dir=args.runs,
        model=model,
        db_path=db,
    )
    return 0


def _cmd_chat_log(args: argparse.Namespace) -> int:
    """Print recent chat turns or one session (for shop owners)."""
    from graphet_ext.chat.store import ChatLogStore

    store = ChatLogStore(args.db)
    try:
        if args.sessions:
            for s in store.list_sessions(limit=args.limit):
                print(
                    f"{s['session_id']}\tturns={s['turn_count']}\t"
                    f"{s['first_at']} → {s['last_at']}"
                )
            return 0
        if args.session:
            rows = store.list_session(args.session, limit=args.limit)
        elif args.questions:
            rows = list(store.iter_user_questions(limit=args.limit))
        else:
            rows = store.recent(limit=args.limit)
        for r in rows:
            flag = ""
            if r.used_knowledge:
                flag += "K"
            if r.used_calculation:
                flag += "C"
            flag = f"[{flag}] " if flag else ""
            one = r.content.replace("\n", " ")
            if len(one) > 160:
                one = one[:157] + "…"
            print(f"{r.created_at}\t{r.session_id[:8]}…\t{r.role}\t{flag}{one}")
        return 0
    finally:
        store.close()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="graphet-ext", description="SMB ops for graphet + graphet-ext")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("doctor", help="Health check project layout")
    d.add_argument("--root", default=".")
    d.add_argument("--require-openai", action="store_true")
    d.set_defaults(func=_cmd_doctor)

    i = sub.add_parser("init", help="Scaffold data/, runs/, kb/, .env.example")
    i.add_argument("root", nargs="?", default=".")
    i.add_argument("--force", action="store_true")
    i.add_argument("--no-kb", action="store_true", help="Skip sample kb packs")
    i.set_defaults(func=_cmd_init)

    k = sub.add_parser("kb-reindex", help="Index OKF packs into SQLite FTS")
    k.add_argument("--kb", default="kb")
    k.add_argument("--db", default="data/kb.sqlite")
    k.add_argument("--pack", default=None, help="Single pack dir name under kb/")
    k.add_argument("--prune", action="store_true")
    k.set_defaults(func=_cmd_kb_reindex)

    r = sub.add_parser("runs-inspect", help="Inspect a graphet run directory")
    r.add_argument("--runs", default="runs")
    r.add_argument("--workflow", required=True)
    r.add_argument("--run-id", required=True)
    r.add_argument("--db", default=None, help="Optional history DB to link interaction")
    r.set_defaults(func=_cmd_runs_inspect)

    g = sub.add_parser("gates-digest", help="Print (or email) waiting approvals")
    g.add_argument("--runs", default="runs")
    g.add_argument("--workflow", default=None)
    g.add_argument("--base-url", default=None, help="Approval UI base for links")
    g.add_argument("--to", default=None, help="Email digest to this address")
    g.add_argument("--smtp", action="store_true", help="Use SmtpSendPort from env")
    g.set_defaults(func=_cmd_gates_digest)

    gc = sub.add_parser("runs-gc", help="Delete old run directories")
    gc.add_argument("--runs", default="runs")
    gc.add_argument("--days", type=int, default=30)
    gc.add_argument("--workflow", default=None)
    gc.add_argument("--execute", action="store_true", help="Actually delete (default dry-run)")
    gc.set_defaults(func=_cmd_runs_gc)

    a = sub.add_parser("approvals-serve", help="Minimal HTML approval inbox")
    a.add_argument("--runs", default="runs")
    a.add_argument("--host", default="127.0.0.1")
    a.add_argument("--port", type=int, default=8765)
    a.add_argument("--secret", default=None, help="HMAC secret (or GRAPHET_APPROVAL_SECRET)")
    a.add_argument("--require-token", action="store_true")
    a.set_defaults(func=_cmd_approvals_serve)

    ch = sub.add_parser(
        "chat-serve",
        help="Site chat: KnowledgeAgent graph + /v1/chat + embeddable widget",
    )
    ch.add_argument("--host", default="127.0.0.1")
    ch.add_argument("--port", type=int, default=8787)
    ch.add_argument("--kb", default="kb", help="Knowledge root (packs under this dir)")
    ch.add_argument("--runs", default="runs")
    ch.add_argument(
        "--db",
        default="data/chat.sqlite",
        help="SQLite chat log (session_id, time, content)",
    )
    ch.add_argument(
        "--no-db",
        action="store_true",
        help="Disable durable chat logging",
    )
    ch.add_argument(
        "--model",
        default=None,
        help="LLM model id (default GRAPHET_YAML_MODEL or openai:gpt-5.4-nano)",
    )
    ch.set_defaults(func=_cmd_chat_serve)

    cl = sub.add_parser(
        "chat-log",
        help="Show visitor chat turns from data/chat.sqlite",
    )
    cl.add_argument("--db", default="data/chat.sqlite")
    cl.add_argument("--limit", type=int, default=40)
    cl.add_argument("--session", default=None, help="Filter one session_id")
    cl.add_argument(
        "--questions",
        action="store_true",
        help="Only visitor (user) messages",
    )
    cl.add_argument(
        "--sessions",
        action="store_true",
        help="List sessions instead of turns",
    )
    cl.set_defaults(func=_cmd_chat_log)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
