"""File helpers shared by the discovery modules."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_MAX_TEXT_BYTES = 1_000_000


def read_text(path: Path) -> tuple[str, int]:
    """Return the text, capped at 1 MB, and the full size on disk."""
    size = path.stat().st_size
    with path.open("rb") as handle:
        data = handle.read(_MAX_TEXT_BYTES + 1)
    return data.decode("utf-8", errors="ignore"), size


def frontmatter(text: str) -> str:
    """Return the text between the opening and closing `---`, or an empty string."""
    if not text.startswith("---"):
        return ""
    end = text.find("\n---", 3)
    return "" if end == -1 else text[3:end]


def load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None
