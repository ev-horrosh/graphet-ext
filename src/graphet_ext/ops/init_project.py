"""Scaffold a minimal graphet-ext project layout."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


_ENV_EXAMPLE = """\
# graphet-ext / graphet
OPENAI_API_KEY=
GRAPHET_YAML_MODEL=openai:gpt-5.4-nano
GRAPHET_STRONG_MODEL=
GRAPHET_DB_PATH=data/app.db
GRAPHET_KB_ROOT=kb
GRAPHET_RUNS_DIR=runs
GRAPHET_WORKFLOW=email_triage

# SMTP (SmtpSendPort)
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=
SMTP_TLS=1

# Approval UI magic links (optional)
GRAPHET_APPROVAL_SECRET=change-me-in-production
"""

_README = """\
# graphet-ext app

## Layout

```text
data/app.db     # SQLite history
runs/           # graphet FilePersistence
kb/             # OKF knowledge packs
agents/         # workflow YAML (optional)
.env            # secrets (copy from .env.example)
```

## Commands

```bash
uv run graphet-ext doctor
uv run graphet-ext kb-reindex
uv run graphet-ext runs-inspect --workflow <name> --run-id <id>
uv run graphet-ext approvals-serve --port 8765
uv run graphet-ext gates-digest
uv run graphet-ext runs-gc --days 30 --dry-run
```

See graphet-ext docs: tutorials/smb-ops-five.md
"""

_KB_HOURS = """\
---
type: Reference
title: Business hours
tags: [hours, schedule]
description: Default shop hours
---

Mon–Fri 8:00 AM–5:00 PM. Closed weekends and major holidays.
Emergency after-hours dispatch may apply (see pricing).
"""

_KB_PRICING = """\
---
type: Reference
title: Labor rates
tags: [pricing, labor]
description: Standard labor rates
---

Standard labor: $95/hour. Emergency dispatch: $189 plus labor.
Quotes are estimates until site visit.
"""

_GITIGNORE = """\
.env
data/*.db
data/*.sqlite
runs/
__pycache__/
.venv/
*.pyc
"""


@dataclass
class InitResult:
    root: Path
    created: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def init_project(
    root: str | Path = ".",
    *,
    force: bool = False,
    with_sample_kb: bool = True,
) -> InitResult:
    """Create data/, runs/, kb/, .env.example, README stub."""
    root_p = Path(root).resolve()
    root_p.mkdir(parents=True, exist_ok=True)
    result = InitResult(root=root_p)

    def write(rel: str, content: str, *, binary: bool = False) -> None:
        path = root_p / rel
        if path.exists() and not force:
            result.skipped.append(rel)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        if binary:
            path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
        else:
            path.write_text(content, encoding="utf-8")
        result.created.append(rel)

    for d in ("data", "runs", "kb", "agents"):
        p = root_p / d
        if p.exists() and not force:
            result.skipped.append(d + "/")
        else:
            p.mkdir(parents=True, exist_ok=True)
            result.created.append(d + "/")

    write(".env.example", _ENV_EXAMPLE)
    write(".gitignore", _GITIGNORE)
    write("README.md", _README)
    write("data/.gitkeep", "")
    write("runs/.gitkeep", "")
    write("agents/.gitkeep", "")

    if with_sample_kb:
        write("kb/hours/business-hours.md", _KB_HOURS)
        write("kb/pricing/labor-rates.md", _KB_PRICING)

    # migrate empty db
    try:
        from graphet_ext.history.sqlite import SqliteHistoryStore

        db = root_p / "data" / "app.db"
        if not db.exists() or force:
            store = SqliteHistoryStore(db)
            store.migrate()
            store.close()
            if "data/app.db" not in result.created:
                result.created.append("data/app.db")
    except Exception:
        pass

    return result
