"""Health checks for a graphet-ext project layout."""

from __future__ import annotations

import importlib.util
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class DoctorReport:
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks)

    def format(self) -> str:
        lines = ["graphet-ext doctor"]
        for c in self.checks:
            mark = "OK" if c.ok else "FAIL"
            extra = f" — {c.detail}" if c.detail else ""
            lines.append(f"  [{mark}] {c.name}{extra}")
        lines.append("ALL OK" if self.ok else "ISSUES FOUND")
        return "\n".join(lines)


def run_doctor(
    *,
    root: str | Path = ".",
    require_openai: bool = False,
    env: dict[str, str] | None = None,
) -> DoctorReport:
    """Run setup checks under *root* (default cwd)."""
    root_p = Path(root).resolve()
    e = env if env is not None else dict(os.environ)
    report = DoctorReport()

    # graphet
    try:
        import graphet  # noqa: F401

        report.checks.append(CheckResult("graphet import", True, getattr(graphet, "__version__", "ok")))
    except Exception as exc:
        report.checks.append(CheckResult("graphet import", False, str(exc)))

    # graphet-ext
    try:
        import graphet_ext  # noqa: F401

        report.checks.append(
            CheckResult("graphet-ext import", True, getattr(graphet_ext, "__version__", "ok"))
        )
    except Exception as exc:
        report.checks.append(CheckResult("graphet-ext import", False, str(exc)))

    # dirs
    for name, rel in (
        ("data dir", "data"),
        ("runs dir", "runs"),
        ("kb dir", "kb"),
    ):
        p = root_p / rel
        if p.is_dir():
            writable = os.access(p, os.W_OK)
            report.checks.append(
                CheckResult(name, writable, str(p) if writable else f"not writable: {p}")
            )
        else:
            report.checks.append(CheckResult(name, False, f"missing: {p}"))

    # db path parent
    db_path = Path(e.get("GRAPHET_DB_PATH") or root_p / "data" / "app.db")
    if not db_path.is_absolute():
        db_path = root_p / db_path
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        from graphet_ext.history.sqlite import SqliteHistoryStore

        store = SqliteHistoryStore(db_path)
        store.migrate()
        store.close()
        report.checks.append(CheckResult("sqlite migrate", True, str(db_path)))
    except Exception as exc:
        report.checks.append(CheckResult("sqlite migrate", False, str(exc)))

    # kb packs
    kb = root_p / (e.get("GRAPHET_KB_ROOT") or "kb")
    if kb.is_dir():
        packs = [p.name for p in kb.iterdir() if p.is_dir() and any(p.rglob("*.md"))]
        report.checks.append(
            CheckResult(
                "kb packs",
                True,
                f"{len(packs)} pack(s): {', '.join(packs[:8]) or '(empty)'}",
            )
        )
    else:
        report.checks.append(CheckResult("kb packs", False, f"missing: {kb}"))

    # openai key
    key = (e.get("OPENAI_API_KEY") or "").strip()
    if require_openai:
        report.checks.append(
            CheckResult("OPENAI_API_KEY", bool(key), "set" if key else "missing")
        )
    else:
        report.checks.append(
            CheckResult(
                "OPENAI_API_KEY",
                True,
                "set" if key else "not set (ok if no LLM steps)",
            )
        )

    # dotenv optional
    dotenv_ok = importlib.util.find_spec("dotenv") is not None
    report.checks.append(
        CheckResult("python-dotenv", True, "installed" if dotenv_ok else "not installed (optional)")
    )

    return report
