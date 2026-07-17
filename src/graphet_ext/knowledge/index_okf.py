"""Index OKF markdown packs into SQLite FTS (source of truth → query index)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphet_ext.knowledge.backends import SqliteKnowledgeBackend
from graphet_ext.knowledge.okf import OkfKnowledge


@dataclass
class IndexResult:
    """Outcome of an OKF → FTS index run."""

    upserted: int = 0
    pruned: int = 0
    errors: list[str] = field(default_factory=list)
    concept_ids: list[str] = field(default_factory=list)


async def index_okf_to_sqlite_async(
    okf_root: str | Path,
    db_path: str | Path | None = None,
    *,
    id_prefix: str = "",
    prune: bool = False,
    default_type: str = "Note",
    summary_chars: int = 200,
    backend: SqliteKnowledgeBackend | None = None,
) -> IndexResult:
    """Async: load all OKF concepts under *okf_root* into SQLite FTS."""
    root = Path(okf_root)
    result = IndexResult()
    if not root.is_dir():
        result.errors.append(f"okf_root not a directory: {okf_root}")
        return result

    own_backend = backend is None
    if backend is None:
        if db_path is None:
            result.errors.append("db_path or backend is required")
            return result
        fts = SqliteKnowledgeBackend(db_path=db_path)
    else:
        fts = backend

    try:
        kb = OkfKnowledge(
            root,
            default_type=default_type,
            summary_chars=summary_chars,
            cache_bodies=True,
        )
        entries = await kb.index()
        seen: set[str] = set()
        for entry in entries:
            cid = str(entry.id)
            full_id = f"{id_prefix}{cid}" if id_prefix else cid
            try:
                chunk = await kb.get(cid)
                if chunk is None:
                    result.errors.append(f"missing body for {cid}")
                    continue
                title = chunk.title or entry.title or cid
                body = chunk.text or ""
                tags = list(entry.tags or [])
                meta = dict(entry.meta or {})
                meta.setdefault("okf_root", str(root))
                meta.setdefault("source_id", cid)
                fts.upsert(
                    id=full_id,
                    title=title,
                    body=body,
                    path=entry.path,
                    tags=tags,
                    meta=meta,
                )
                seen.add(full_id)
                result.upserted += 1
                result.concept_ids.append(full_id)
            except Exception as exc:
                result.errors.append(f"{cid}: {exc}")

        if prune:
            result.pruned = _prune_missing(fts, keep=seen, id_prefix=id_prefix)
    except Exception as exc:
        result.errors.append(str(exc))
    finally:
        if own_backend:
            fts.close()

    return result


def index_okf_to_sqlite(
    okf_root: str | Path,
    db_path: str | Path,
    *,
    id_prefix: str = "",
    prune: bool = False,
    default_type: str = "Note",
    summary_chars: int = 200,
    backend: SqliteKnowledgeBackend | None = None,
) -> IndexResult:
    """Sync wrapper around :func:`index_okf_to_sqlite_async` (for scripts/tests)."""
    return _run(
        index_okf_to_sqlite_async(
            okf_root,
            db_path,
            id_prefix=id_prefix,
            prune=prune,
            default_type=default_type,
            summary_chars=summary_chars,
            backend=backend,
        )
    )


async def index_kb_root_to_sqlite_async(
    kb_root: str | Path,
    db_path: str | Path,
    *,
    prune: bool = False,
    **okf_kwargs: Any,
) -> IndexResult:
    """Index every OKF pack under *kb_root* into one FTS database."""
    root = Path(kb_root)
    combined = IndexResult()
    if not root.is_dir():
        combined.errors.append(f"kb_root not a directory: {kb_root}")
        return combined

    backend = SqliteKnowledgeBackend(db_path=db_path)
    try:
        all_keep: set[str] = set()
        for sub in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
            if not any(sub.rglob("*.md")):
                continue
            prefix = f"{sub.name}/"
            part = await index_okf_to_sqlite_async(
                sub,
                None,
                id_prefix=prefix,
                prune=False,
                backend=backend,
                **okf_kwargs,
            )
            combined.upserted += part.upserted
            combined.errors.extend(part.errors)
            combined.concept_ids.extend(part.concept_ids)
            all_keep.update(part.concept_ids)
        if prune:
            combined.pruned = _prune_missing(backend, keep=all_keep, id_prefix="")
    finally:
        backend.close()
    return combined


def index_kb_root_to_sqlite(
    kb_root: str | Path,
    db_path: str | Path,
    *,
    prune: bool = False,
    **okf_kwargs: Any,
) -> IndexResult:
    """Sync wrapper for :func:`index_kb_root_to_sqlite_async`."""
    return _run(
        index_kb_root_to_sqlite_async(kb_root, db_path, prune=prune, **okf_kwargs)
    )


def _run(coro: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    # Already inside an event loop — run in a fresh thread
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _prune_missing(
    fts: SqliteKnowledgeBackend,
    *,
    keep: set[str],
    id_prefix: str,
) -> int:
    """Delete FTS rows not in *keep* (optionally limited to *id_prefix*)."""
    cur = fts._conn.cursor()
    if id_prefix:
        cur.execute(
            f"SELECT id FROM {fts.table} WHERE id LIKE ?",
            (f"{id_prefix}%",),
        )
    else:
        cur.execute(f"SELECT id FROM {fts.table}")
    existing = [str(r[0]) for r in cur.fetchall()]
    removed = 0
    for doc_id in existing:
        if doc_id not in keep:
            cur.execute(f"DELETE FROM {fts.table} WHERE id = ?", (doc_id,))
            removed += 1
    fts._conn.commit()
    return removed
