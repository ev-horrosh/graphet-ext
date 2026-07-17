"""OKF knowledge authoring: plan types + disk writer.

  text → KnowledgeAuthor.propose (e.g. PydanticAiKnowledgeAuthor)
       → OkfBundleWriter.apply
       → OkfKnowledge.reload / retrieve
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

from graphet_ext.knowledge.okf import (
    KbIndexEntry,
    OkfKnowledge,
    concept_id_from_path,
    render_index_markdown,
    render_okf_markdown,
    slugify,
    utc_timestamp,
)


class DocAction(str, Enum):
    """What to do with a proposed document relative to the bundle."""

    CREATE = "create"  # new file only; skip if id/path already exists
    UPSERT = "upsert"  # create or replace body/meta
    MERGE = "merge"  # append new body section if file exists
    SKIP = "skip"  # no write (author decided noise)


@dataclass
class OkfDocProposal:
    """One OKF concept to write under the bundle root.

    Concept id (OKF) is derived from ``path`` (path without ``.md``).
    ``id`` is kept as a convenience label; writer prefers path-based id.
    """

    id: str
    title: str
    body: str
    # Relative path under bundle root, e.g. "pricing/labor-rates.md"
    path: str
    type: str = "Note"  # OKF required frontmatter field
    description: str | None = None
    tags: list[str] = field(default_factory=list)
    resource: str | None = None
    action: DocAction = DocAction.UPSERT
    extra_meta: dict[str, Any] = field(default_factory=dict)
    rationale: str = ""  # why this page (debug / human review)

    def normalized_path(self) -> str:
        p = self.path.replace("\\", "/").lstrip("/")
        if not p.endswith(".md"):
            p = f"{p}.md" if not p.endswith("/") else f"{p}{self.id}.md"
        # prevent path escape
        parts = [x for x in p.split("/") if x and x not in (".", "..")]
        return "/".join(parts)


@dataclass
class OkfIngestPlan:
    """Authoring result: zero or more document proposals + notes."""

    docs: list[OkfDocProposal]
    source_summary: str = ""
    warnings: list[str] = field(default_factory=list)
    model: str | None = None  # e.g. "openai:gpt-5.4-nano"


@dataclass
class ApplyResult:
    """Filesystem outcomes from applying a plan."""

    written: list[str] = field(default_factory=list)  # relative paths
    updated: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@runtime_checkable
class KnowledgeAuthor(Protocol):
    """Turn raw text (+ optional existing KB snapshot) into an ingest plan."""

    async def propose(
        self,
        text: str,
        *,
        existing: OkfKnowledge | None = None,
        default_folder: str = "inbox",
        mode: Literal["bootstrap", "update"] = "bootstrap",
    ) -> OkfIngestPlan:
        """Propose OKF docs from unstructured notes / transcript.

        Args:
            text: Raw source (transcript, email dump, SOP draft).
            existing: Current bundle for update/merge awareness.
            default_folder: Topic folder when author cannot classify.
            mode: ``bootstrap`` prefers many new pages; ``update`` prefers
                merging into existing ids when content overlaps.
        """
        ...


class OkfBundleWriter:
    """Apply an :class:`OkfIngestPlan` to a markdown directory on disk."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def apply(self, plan: OkfIngestPlan, *, dry_run: bool = False) -> ApplyResult:
        result = ApplyResult()
        for doc in plan.docs:
            if doc.action == DocAction.SKIP:
                result.skipped.append(doc.id)
                continue
            rel = doc.normalized_path()
            dest = self.root / rel
            try:
                self._apply_one(doc, dest, rel, result, dry_run=dry_run)
            except OSError as exc:
                result.errors.append(f"{rel}: {exc}")

        # After all docs: regenerate root index.md and update log.md
        if not dry_run:
            self._regenerate_root_index()
            self._update_log(result)

        return result

    def _regenerate_root_index(self) -> None:
        """Write/update root index.md from current bundle catalog."""
        import asyncio

        try:
            kb = OkfKnowledge(self.root)
            # index() is async - handle both sync and async contexts
            try:
                loop = asyncio.get_running_loop()
                # We're in an async context - can't use asyncio.run()
                # Use run_coroutine_threadsafe as fallback or skip
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as executor:
                    future = executor.submit(asyncio.run, kb.index())
                    entries = future.result(timeout=30)
            except RuntimeError:
                # No running loop - safe to use asyncio.run()
                entries = asyncio.run(kb.index())

            index_entries = [
                KbIndexEntry(
                    id=e.id,
                    title=e.title,
                    path=e.path,
                    tags=list(e.tags),
                    summary=e.summary,
                    source=e.source,
                    meta=dict(e.meta),
                )
                for e in entries
            ]
            index_md = render_index_markdown(
                index_entries, heading="Knowledge Base", okf_version="0.1"
            )
            (self.root / "index.md").write_text(index_md, encoding="utf-8")
        except Exception:
            # Best effort; don't fail the whole apply
            pass

    def _update_log(self, result: ApplyResult) -> None:
        """Append an entry to log.md with change summary."""
        log_path = self.root / "log.md"
        ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

        entry_lines = [f"## {ts}"]
        if result.written:
            entry_lines.append("### Created")
            for p in result.written:
                entry_lines.append(f"- `{p}`")
        if result.updated:
            entry_lines.append("### Updated")
            for p in result.updated:
                entry_lines.append(f"- `{p}`")
        if result.skipped:
            entry_lines.append("### Skipped")
            for p in result.skipped:
                entry_lines.append(f"- `{p}`")
        if result.errors:
            entry_lines.append("### Errors")
            for e in result.errors:
                entry_lines.append(f"- `{e}`")

        new_entry = "\n".join(entry_lines) + "\n"

        if log_path.is_file():
            old = log_path.read_text(encoding="utf-8")
            # Prepend new entry after frontmatter if present, else at top
            if old.startswith("---"):
                # Find second ---
                parts = old.split("---", 2)
                if len(parts) >= 3:
                    new_content = "---\n".join([parts[0], parts[1], parts[2] + "\n" + new_entry])
                else:
                    new_content = old + "\n" + new_entry
            else:
                new_content = new_entry + "\n" + old
            log_path.write_text(new_content, encoding="utf-8")
        else:
            # Create new log with okf_version frontmatter
            log_content = (
                "---\n"
                f'okf_version: "0.1"\n'
                f'title: "Change Log"\n'
                f"type: log\n"
                "---\n\n"
                "# Change Log\n\n"
                + new_entry
            )
            log_path.write_text(log_content, encoding="utf-8")

    def _apply_one(
        self,
        doc: OkfDocProposal,
        dest: Path,
        rel: str,
        result: ApplyResult,
        *,
        dry_run: bool,
    ) -> None:
        exists = dest.is_file()
        if doc.action == DocAction.CREATE and exists:
            result.skipped.append(rel)
            return

        if doc.action == DocAction.MERGE and exists:
            old = dest.read_text(encoding="utf-8")
            from graphet_ext.knowledge.okf import parse_frontmatter

            meta, old_body = parse_frontmatter(old)
            tags = list(doc.tags)
            if meta.get("tags"):
                prior = meta["tags"]
                if isinstance(prior, str):
                    prior = [prior]
                tags = list(dict.fromkeys([*prior, *tags]))
            body = old_body.rstrip() + "\n\n---\n\n" + doc.body.strip()
            title = str(meta.get("title") or doc.title)
            concept_type = str(
                doc.type or meta.get("type") or "Note"
            )
            description = doc.description or meta.get("description") or meta.get(
                "summary"
            )
            # strip fields we re-emit explicitly
            extra = {
                k: v
                for k, v in {**meta, **doc.extra_meta}.items()
                if k
                not in (
                    "type",
                    "title",
                    "description",
                    "summary",
                    "tags",
                    "resource",
                    "timestamp",
                    "id",
                )
            }
            content = render_okf_markdown(
                type=concept_type,
                title=title,
                description=str(description) if description else None,
                body=body,
                tags=tags,
                resource=doc.resource or meta.get("resource"),
                timestamp=utc_timestamp(),
                extra_meta=extra,
            )
            if not dry_run:
                dest.write_text(content, encoding="utf-8")
            result.updated.append(rel)
            return

        # CREATE (new) or UPSERT — concept id is path without .md
        _ = concept_id_from_path(rel)
        content = render_okf_markdown(
            type=doc.type or "Note",
            title=doc.title,
            description=doc.description,
            body=doc.body,
            tags=doc.tags,
            resource=doc.resource,
            timestamp=utc_timestamp(),
            extra_meta=doc.extra_meta,
        )
        if not dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
        if exists:
            result.updated.append(rel)
        else:
            result.written.append(rel)


async def author_and_apply(
    author: KnowledgeAuthor,
    text: str,
    root: str | Path,
    *,
    mode: Literal["bootstrap", "update"] = "bootstrap",
    default_folder: str = "inbox",
    dry_run: bool = False,
    reload_existing: bool = True,
) -> tuple[OkfIngestPlan, ApplyResult]:
    """Convenience: propose from text then write into *root*."""
    existing: OkfKnowledge | None = None
    root_path = Path(root)
    if reload_existing and root_path.is_dir() and any(root_path.rglob("*.md")):
        existing = OkfKnowledge(root_path)
    plan = await author.propose(
        text,
        existing=existing,
        default_folder=default_folder,
        mode=mode,
    )
    writer = OkfBundleWriter(root_path)
    applied = writer.apply(plan, dry_run=dry_run)
    return plan, applied


def upsert_concept(
    root: str | Path,
    concept_id: str,
    title: str,
    body: str,
    *,
    type: str = "Note",
    description: str | None = None,
    tags: list[str] | None = None,
    resource: str | None = None,
    extra_meta: dict[str, Any] | None = None,
) -> ApplyResult:
    """Synchronously create or update a single OKF concept.

    Args:
        root: Bundle root directory (e.g. "kb/faq")
        concept_id: Stable ID (used as path without .md, e.g. "working_hours")
        title: Human-readable title
        body: Markdown body content
        type: OKF type (Playbook, Reference, Note, Policy, etc.)
        description: Short summary for index
        tags: List of tags
        resource: Canonical URI
        extra_meta: Additional frontmatter fields

    Returns:
        ApplyResult with written/updated/skipped paths
    """
    from graphet_ext.knowledge.okf import utc_timestamp
    from graphet_ext.knowledge.author import DocAction, OkfBundleWriter, OkfDocProposal, OkfIngestPlan

    path = f"{concept_id}.md" if not concept_id.endswith(".md") else concept_id
    doc = OkfDocProposal(
        id=concept_id,
        title=title,
        body=body,
        path=path,
        type=type,
        description=description,
        tags=tags or [],
        resource=resource,
        action=DocAction.UPSERT,
        extra_meta=extra_meta or {},
    )
    plan = OkfIngestPlan(docs=[doc])
    writer = OkfBundleWriter(root)
    return writer.apply(plan)


__all__ = [
    "DocAction",
    "OkfDocProposal",
    "OkfIngestPlan",
    "ApplyResult",
    "KnowledgeAuthor",
    "OkfBundleWriter",
    "author_and_apply",
    "upsert_concept",
]
