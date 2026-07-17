"""Open Knowledge Format (OKF) v0.1 bundle adapter.

Implements the vendor-neutral format described in Google's OKF draft:

  https://github.com/GoogleCloudPlatform/knowledge-catalog/blob/main/okf/SPEC.md

A **bundle** is a directory of markdown *concept* files with YAML frontmatter.
There is no Google Cloud runtime dependency — only files on disk.

OKF v0.1 highlights used here
-----------------------------
* Concept ID = relative path without ``.md`` (e.g. ``pricing/labor-rates``).
* Required frontmatter field: ``type`` (unknown types tolerated).
* Recommended: ``title``, ``description``, ``resource``, ``tags``, ``timestamp``.
* Reserved filenames: ``index.md`` (progressive disclosure), ``log.md`` (history).
* Bodies loaded only via ``get`` / ``get_many`` / top-N ``retrieve``.

Access model (agent-safe)
-------------------------
1. ``progressive_map()`` or ``index()`` — map only (no full bodies).
2. Agent chooses concept ids / paths.
3. ``get`` / ``get_many`` — open exactly those files.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from graphet_ext.knowledge.types import KbChunk, KbIndexEntry

OKF_VERSION = "0.1"

# SPEC §3.1 — reserved filenames (not concept documents)
RESERVED_NAMES = frozenset({"index.md", "log.md"})

_FRONTMATTER_RE = re.compile(
    r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z",
    re.DOTALL,
)

# index.md bullet: * [Title](path) - description
_INDEX_LINK_RE = re.compile(
    r"^\s*[\*\-]\s+\[([^\]]+)\]\(([^)]+)\)(?:\s*[-–—:]\s*(.*))?$",
    re.MULTILINE,
)


def _parse_scalar(raw: str) -> Any:
    raw = raw.strip()
    if not raw:
        return ""
    if (raw.startswith('"') and raw.endswith('"')) or (
        raw.startswith("'") and raw.endswith("'")
    ):
        return raw[1:-1]
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        if not inner:
            return []
        items: list[str] = []
        for part in inner.split(","):
            part = part.strip()
            if (part.startswith('"') and part.endswith('"')) or (
                part.startswith("'") and part.endswith("'")
            ):
                items.append(part[1:-1])
            else:
                items.append(part)
        return items
    low = raw.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~", "none"):
        return None
    try:
        if "." in raw:
            return float(raw)
        return int(raw)
    except ValueError:
        return raw


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Minimal YAML frontmatter parser (key: value and simple lists)."""
    m = _FRONTMATTER_RE.match(text)
    if not m:
        return {}, text
    meta: dict[str, Any] = {}
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, _, value = line.partition(":")
        meta[key.strip()] = _parse_scalar(value)
    return meta, m.group(2)


_parse_frontmatter = parse_frontmatter


def _format_yaml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        if not value:
            return "[]"
        inner = ", ".join(
            f'"{v}"' if isinstance(v, str) and ("," in v or " " in v) else str(v)
            for v in value
        )
        return f"[{inner}]"
    s = str(value)
    if ":" in s or s.startswith("#") or s.strip() != s:
        return f'"{s}"'
    return s


def concept_id_from_path(rel_path: str) -> str:
    """OKF concept ID: bundle-relative path with ``.md`` removed."""
    rel = rel_path.replace("\\", "/").lstrip("/")
    if rel.endswith(".md"):
        rel = rel[: -len(".md")]
    return rel


def path_from_concept_id(concept_id: str) -> str:
    """Concept id → relative ``.md`` path."""
    cid = concept_id.replace("\\", "/").lstrip("/")
    if cid.endswith(".md"):
        return cid
    return f"{cid}.md"


def slugify(text: str) -> str:
    """Filesystem-safe path segment."""
    s = text.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = s.strip("-")
    return s or "untitled"


def render_okf_markdown(
    *,
    type: str,
    body: str,
    title: str | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
    resource: str | None = None,
    timestamp: str | None = None,
    extra_meta: dict[str, Any] | None = None,
    # Deprecated alias: older call sites used id= + summary=
    id: str | None = None,  # noqa: A002 — kept for backward-compat kwargs only
    summary: str | None = None,
) -> str:
    """Serialize an OKF v0.1 concept document (frontmatter + body).

    ``type`` is required by the spec. ``id`` is *not* a frontmatter field in
    OKF v0.1 (concept id is the file path); the ``id`` kwarg is ignored for
    frontmatter and only kept so older call sites do not break.
    """
    _ = id  # path-derived at write time; not stored in frontmatter
    meta: dict[str, Any] = {"type": type}
    if title:
        meta["title"] = title
    desc = description if description is not None else summary
    if desc:
        meta["description"] = desc
    if resource:
        meta["resource"] = resource
    if tags:
        meta["tags"] = list(tags)
    if timestamp:
        meta["timestamp"] = timestamp
    if extra_meta:
        for k, v in extra_meta.items():
            if k in ("id", "path", "type", "title", "description", "tags", "summary"):
                continue
            meta[k] = v

    # Stable field order per SPEC examples
    order = ["type", "title", "description", "resource", "tags", "timestamp"]
    lines = ["---"]
    seen: set[str] = set()
    for key in order:
        if key in meta:
            lines.append(f"{key}: {_format_yaml_value(meta[key])}")
            seen.add(key)
    for key, value in meta.items():
        if key not in seen:
            lines.append(f"{key}: {_format_yaml_value(value)}")
    lines.append("---")
    lines.append("")
    lines.append(body.strip())
    lines.append("")
    return "\n".join(lines)


def render_index_markdown(
    entries: list[KbIndexEntry],
    *,
    heading: str = "Concepts",
    okf_version: str | None = OKF_VERSION,
) -> str:
    """Generate a progressive-disclosure ``index.md`` body (SPEC §6).

    Note: root ``index.md`` MAY carry frontmatter only for ``okf_version``;
    we emit a simple listing without frontmatter by default (valid per §6).
    """
    lines: list[str] = []
    if okf_version:
        lines.extend(["---", f'okf_version: "{okf_version}"', "---", ""])
    lines.append(f"# {heading}")
    lines.append("")
    for e in entries:
        path = e.path or path_from_concept_id(e.id)
        # relative link form used in index listings
        desc = e.summary or ""
        if desc:
            lines.append(f"* [{e.title}]({path}) - {desc}")
        else:
            lines.append(f"* [{e.title}]({path})")
    lines.append("")
    return "\n".join(lines)


def _normalize_tags(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        return [t.strip() for t in raw.split(",") if t.strip()]
    return [str(t) for t in raw]


def _description_from_meta(meta: dict[str, Any], *, max_chars: int) -> str | None:
    # OKF uses description; accept summary as non-standard alias
    raw = meta.get("description")
    if raw is None:
        raw = meta.get("summary")
    if raw is None:
        return None
    s = str(raw).strip()
    if len(s) > max_chars:
        return s[: max_chars - 1] + "…"
    return s


def _score_index(query: str, entry: KbIndexEntry) -> float:
    """Score using only index fields (never requires body on disk)."""
    q = query.lower().strip()
    if not q:
        return 0.0
    terms = [t for t in re.split(r"\s+", q) if t]
    if not terms:
        return 0.0
    concept_type = str(entry.meta.get("type") or "").lower()
    hay_title = entry.title.lower()
    hay_tags = " ".join(entry.tags).lower()
    hay_path = (entry.path or "").lower()
    hay_sum = (entry.summary or "").lower()
    score = 0.0
    for term in terms:
        if term in hay_title:
            score += 3.0
        if term in hay_tags:
            score += 2.0
        if term in hay_path:
            score += 1.5
        if term in hay_sum:
            score += 1.0
        if term in concept_type:
            score += 1.5
    return score


@dataclass
class _OkfRecord:
    entry: KbIndexEntry
    abs_path: Path
    body: str | None = field(default=None, repr=False)


@dataclass
class ConformanceReport:
    """Result of checking a bundle against OKF v0.1 soft rules."""

    ok: bool
    concept_count: int
    missing_type: list[str] = field(default_factory=list)
    missing_frontmatter: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


class OkfKnowledge:
    """OKF v0.1 knowledge bundle: map first, full text on demand.

    Parameters
    ----------
    root:
        Bundle directory.
    default_type:
        If a concept lacks ``type``, store this value and record a
        conformance warning (SPEC requires ``type``; we stay permissive).
    summary_chars:
        Max length for index ``description`` snippets.
    cache_bodies:
        Cache full bodies after first ``get``.
    """

    def __init__(
        self,
        root: str | Path,
        *,
        default_type: str = "Note",
        summary_chars: int = 200,
        cache_bodies: bool = True,
    ) -> None:
        self.root = Path(root)
        self.default_type = default_type
        self.summary_chars = summary_chars
        self.cache_bodies = cache_bodies
        self._records: dict[str, _OkfRecord] = {}
        self._missing_type: list[str] = []
        self._missing_frontmatter: list[str] = []
        self._load_index()

    def _load_index(self) -> None:
        if not self.root.is_dir():
            raise FileNotFoundError(f"OKF bundle not found: {self.root}")
        self._records.clear()
        self._missing_type.clear()
        self._missing_frontmatter.clear()

        for path in sorted(self.root.rglob("*.md")):
            if path.name.startswith("."):
                continue
            if path.name in RESERVED_NAMES:
                continue  # index.md / log.md are not concepts

            text = path.read_text(encoding="utf-8")
            meta, _body = parse_frontmatter(text)
            rel = path.relative_to(self.root).as_posix()
            concept_id = concept_id_from_path(rel)

            if not meta:
                self._missing_frontmatter.append(rel)

            concept_type = meta.get("type")
            if not concept_type:
                self._missing_type.append(rel)
                concept_type = self.default_type
            else:
                concept_type = str(concept_type)

            title = str(
                meta.get("title") or path.stem.replace("-", " ").replace("_", " ").title()
            )
            tags = _normalize_tags(meta.get("tags"))
            description = _description_from_meta(meta, max_chars=self.summary_chars)

            # Preserve extra keys (extensions + standard fields we surface)
            extra = {
                k: v
                for k, v in meta.items()
                if k not in ("title", "tags", "description", "summary")
            }
            extra["type"] = concept_type
            if "description" in meta:
                extra["description"] = meta["description"]
            elif "summary" in meta:
                extra["description"] = meta["summary"]

            entry = KbIndexEntry(
                id=concept_id,
                title=title,
                path=rel,
                tags=tags,
                summary=description,  # maps OKF description → index summary field
                source="okf",
                meta=extra,
            )
            self._records[concept_id] = _OkfRecord(
                entry=entry, abs_path=path, body=None
            )

            # Optional non-standard alias: frontmatter `id` → also resolvable
            alias = meta.get("id")
            if alias and str(alias) != concept_id:
                self._records.setdefault(
                    str(alias),
                    self._records[concept_id],
                )

    def reload(self) -> None:
        self._load_index()

    def ids(self) -> list[str]:
        """Primary concept ids (path-based). Excludes duplicate alias keys."""
        primary: list[str] = []
        for cid, rec in self._records.items():
            if rec.entry.id == cid:
                primary.append(cid)
        return sorted(primary)

    def catalog(self) -> list[dict[str, Any]]:
        return [
            {
                "id": r.entry.id,
                "title": r.entry.title,
                "path": r.entry.path,
                "tags": list(r.entry.tags),
                "summary": r.entry.summary,
                "type": r.entry.meta.get("type"),
                "description": r.entry.summary,
            }
            for r in sorted(
                (self._records[i] for i in self.ids()),
                key=lambda x: x.entry.id,
            )
        ]

    def check_conformance(self) -> ConformanceReport:
        """Soft OKF v0.1 check (SPEC §9). Does not raise."""
        missing_type = list(self._missing_type)
        missing_fm = list(self._missing_frontmatter)
        notes: list[str] = []
        if missing_type:
            notes.append(
                f"{len(missing_type)} concept(s) missing required `type` "
                f"(defaulted to {self.default_type!r})"
            )
        if missing_fm:
            notes.append(f"{len(missing_fm)} file(s) missing YAML frontmatter")
        ok = not missing_type and not missing_fm
        return ConformanceReport(
            ok=ok,
            concept_count=len(self.ids()),
            missing_type=missing_type,
            missing_frontmatter=missing_fm,
            notes=notes,
        )

    def read_index_md(self, rel_dir: str = "") -> str | None:
        """Return progressive-disclosure ``index.md`` text if present (SPEC §6)."""
        base = self.root / rel_dir if rel_dir else self.root
        path = base / "index.md"
        if not path.is_file():
            return None
        return path.read_text(encoding="utf-8")

    def write_index_md(
        self,
        *,
        rel_dir: str = "",
        heading: str | None = None,
    ) -> Path:
        """Synthesize ``index.md`` from the current concept catalog (SPEC §6)."""
        prefix = rel_dir.replace("\\", "/").strip("/")
        all_entries = [self._records[i].entry for i in self.ids()]
        if prefix:
            filtered = [
                e
                for e in all_entries
                if (e.path or "").startswith(prefix + "/")
            ]
            entries: list[KbIndexEntry] = []
            for e in filtered:
                p = e.path or ""
                rel_p = p[len(prefix) + 1 :] if p.startswith(prefix + "/") else p
                entries.append(
                    KbIndexEntry(
                        id=e.id,
                        title=e.title,
                        path=rel_p,
                        tags=e.tags,
                        summary=e.summary,
                        source=e.source,
                        meta=e.meta,
                    )
                )
        else:
            entries = all_entries

        text = render_index_markdown(
            entries,
            heading=heading or (prefix or "Concepts"),
            okf_version=OKF_VERSION if not prefix else None,
        )
        dest = (self.root / prefix / "index.md") if prefix else (self.root / "index.md")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        return dest

    async def progressive_map(self, rel_dir: str = "") -> str:
        """Agent entrypoint: prefer on-disk ``index.md``, else synthesize map."""
        existing = self.read_index_md(rel_dir)
        if existing is not None:
            return existing.strip()
        filters = {"path_prefix": rel_dir.rstrip("/") + "/"} if rel_dir else None
        entries = await self.index(filters=filters)
        from graphet_ext.knowledge.map import format_index_for_prompt

        return format_index_for_prompt(entries)

    async def index(
        self,
        *,
        filters: dict[str, Any] | None = None,
    ) -> list[KbIndexEntry]:
        """Catalog map: id/title/path/tags/description — no bodies."""
        filters = filters or {}
        required_tags: set[str] = set()
        if "tags" in filters and filters["tags"] is not None:
            tags_f = filters["tags"]
            if isinstance(tags_f, str):
                required_tags = {tags_f.lower()}
            else:
                required_tags = {str(t).lower() for t in tags_f}

        required_type = filters.get("type")
        prefix = filters.get("path_prefix")
        out: list[KbIndexEntry] = []
        for cid in self.ids():
            e = self._records[cid].entry
            if required_tags and not required_tags.intersection(
                t.lower() for t in e.tags
            ):
                continue
            if required_type and str(e.meta.get("type") or "") != str(required_type):
                continue
            if prefix and not (e.path or "").startswith(str(prefix)):
                continue
            out.append(e)
        return out

    def _resolve(self, id_or_path: str) -> _OkfRecord | None:
        key = id_or_path.replace("\\", "/").lstrip("/")
        if key in self._records:
            return self._records[key]
        cid = concept_id_from_path(key)
        return self._records.get(cid)

    def _read_body(self, rec: _OkfRecord) -> str:
        if rec.body is not None:
            return rec.body
        text = rec.abs_path.read_text(encoding="utf-8")
        _, body = parse_frontmatter(text)
        body = body.strip()
        if self.cache_bodies:
            rec.body = body
        return body

    async def get(self, id: str) -> KbChunk | None:
        rec = self._resolve(id)
        if rec is None:
            return None
        body = self._read_body(rec)
        e = rec.entry
        return KbChunk(
            id=e.id,
            title=e.title,
            text=body,
            score=None,
            source=e.source,
            meta={**e.meta, "path": e.path, "tags": list(e.tags)},
        )

    async def get_many(self, ids: list[str]) -> list[KbChunk]:
        chunks: list[KbChunk] = []
        for i in ids:
            c = await self.get(i)
            if c is not None:
                chunks.append(c)
        return chunks

    async def get_by_path(self, rel_path: str) -> KbChunk | None:
        return await self.get(concept_id_from_path(rel_path))

    async def retrieve(
        self,
        query: str,
        *,
        limit: int = 5,
        filters: dict[str, Any] | None = None,
    ) -> list[KbChunk]:
        """Rank on index fields only; load body for top-N winners only."""
        if limit < 1:
            return []
        entries = await self.index(filters=filters)
        ranked: list[tuple[float, KbIndexEntry]] = []
        for e in entries:
            s = _score_index(query, e)
            if s > 0:
                ranked.append((s, e))
        ranked.sort(key=lambda x: x[0], reverse=True)
        out: list[KbChunk] = []
        for score, e in ranked[:limit]:
            chunk = await self.get(e.id)
            if chunk is None:
                continue
            out.append(
                KbChunk(
                    id=chunk.id,
                    title=chunk.title,
                    text=chunk.text,
                    score=score,
                    source=chunk.source,
                    meta=chunk.meta,
                )
            )
        return out


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
