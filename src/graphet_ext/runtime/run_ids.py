"""Extract graphet run ids without hard-depending on private engine APIs."""

from __future__ import annotations

from typing import Any


def run_id_from(run_or_id: Any) -> str:
    """Normalize a run id from a string or an object with ``.run_id``.

    Accepts:
    - ``str`` (e.g. ``"run_20260715_120000"``)
    - graphet ``RunContext`` (or any object) with a ``run_id`` attribute
    """
    if isinstance(run_or_id, str):
        rid = run_or_id.strip()
        if not rid:
            raise ValueError("run_id string is empty")
        return rid
    rid = getattr(run_or_id, "run_id", None)
    if isinstance(rid, str) and rid.strip():
        return rid.strip()
    raise TypeError(
        f"Cannot extract run_id from {type(run_or_id)!r}; "
        "pass a str or an object with a .run_id attribute"
    )


def last_run_id(engine: Any) -> str | None:
    """Best-effort run id from a :class:`~graphet.WorkflowEngine` after ``run()``.

    Prefers a public ``last_run`` attribute if graphet adds one later; falls back
    to ``_last_run`` (private today). Returns ``None`` if nothing is available.

    Prefer capturing the run id from your own persistence / webhook handler when
    possible so apps do not depend on private engine attributes long-term.
    """
    run = getattr(engine, "last_run", None)
    if run is None:
        run = getattr(engine, "_last_run", None)
    if run is None:
        return None
    try:
        return run_id_from(run)
    except (TypeError, ValueError):
        return None
