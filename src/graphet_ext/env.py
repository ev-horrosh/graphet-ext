"""Load ``.env`` into process env (no-op if python-dotenv missing)."""

from __future__ import annotations

from pathlib import Path


def load_env(*, dotenv_path: str | Path | None = None, override: bool = False) -> bool:
    """Call ``load_dotenv`` so keys like ``OPENAI_API_KEY`` are available.

    Searches cwd and parents when *dotenv_path* is None (typical for CLIs).
    Returns True if dotenv ran, False if the package is not installed.
    """
    try:
        from dotenv import find_dotenv, load_dotenv
    except ImportError:
        return False

    if dotenv_path is not None:
        load_dotenv(dotenv_path, override=override)
        return True

    # find_dotenv walks up from cwd; also try repo root next to this package
    path = find_dotenv(usecwd=True)
    if path:
        load_dotenv(path, override=override)
        return True
    pkg_root = Path(__file__).resolve().parents[2]
    candidate = pkg_root / ".env"
    if candidate.is_file():
        load_dotenv(candidate, override=override)
        return True
    return False
