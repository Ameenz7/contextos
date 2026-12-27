"""File helpers shared by the discovery modules."""

from __future__ import annotations

import json
import os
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


def read_json_object(path: Path) -> dict[str, Any]:
    """Read a config file that is about to be edited. Unlike load_json, invalid content is an error."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON ({exc}); fix it before applying a profile") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    """Replace a config file in one step, keeping its permissions and any symlink to it."""
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    mode = target.stat().st_mode & 0o777 if target.exists() else 0o600
    temporary = target.with_name(target.name + ".contextos-tmp")
    temporary.unlink(missing_ok=True)
    temporary.touch(mode=0o600)
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.chmod(mode)
    os.replace(temporary, target)
