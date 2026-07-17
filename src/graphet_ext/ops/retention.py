"""Run directory retention / garbage collection."""

from __future__ import annotations

import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class GcResult:
    removed: list[str] = field(default_factory=list)
    kept: int = 0
    errors: list[str] = field(default_factory=list)


def gc_runs(
    runs_dir: str | Path,
    *,
    days: int = 30,
    dry_run: bool = True,
    workflow: str | None = None,
) -> GcResult:
    """Remove run directories older than *days* (by directory mtime).

    Never deletes the runs root itself. Use dry_run=True first.
    """
    root = Path(runs_dir)
    result = GcResult()
    if not root.is_dir():
        result.errors.append(f"not a directory: {root}")
        return result
    if days < 1:
        result.errors.append("days must be >= 1")
        return result

    cutoff = time.time() - days * 86400
    wf_dirs = [root / workflow] if workflow else [p for p in root.iterdir() if p.is_dir()]

    for wf_dir in wf_dirs:
        if not wf_dir.is_dir():
            continue
        for run_dir in sorted(p for p in wf_dir.iterdir() if p.is_dir()):
            try:
                mtime = run_dir.stat().st_mtime
            except OSError as exc:
                result.errors.append(f"{run_dir}: {exc}")
                continue
            rel = str(run_dir.relative_to(root))
            if mtime < cutoff:
                if dry_run:
                    result.removed.append(f"(dry-run) {rel}")
                else:
                    try:
                        shutil.rmtree(run_dir)
                        result.removed.append(rel)
                    except OSError as exc:
                        result.errors.append(f"{rel}: {exc}")
            else:
                result.kept += 1
    return result
