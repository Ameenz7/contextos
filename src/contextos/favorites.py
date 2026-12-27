"""The user's favorites: selectors to keep, reusable in any profile as `@favorites`."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .config import user_config_dir

FAVORITES_SELECTOR = "@favorites"
KINDS = (
    "skill",
    "command",
    "agent",
    "mcp_server",
    "plugin",
    "hook",
    "instruction",
    "knowledge",
    "bundled",
    "connector",
    "desktop",
    "tool",
    "extension",
    "package",
    "prompt",
)


def favorites_path(home: Path | None = None) -> Path:
    return user_config_dir(home) / "favorites.json"


def validate_selector(selector: str) -> str:
    selector = selector.strip()
    kind, separator, pattern = selector.partition(":")
    if not separator or not pattern or kind not in KINDS:
        raise ValueError(f"invalid favorite {selector!r}; use kind:name with one of: {', '.join(KINDS)}")
    return selector


def load_favorites(home: Path | None = None) -> list[str]:
    path = favorites_path(home)
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"could not read favorites {path}: {exc}") from exc
    items = data.get("favorites") if isinstance(data, dict) else None
    if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
        raise ValueError(f"{path} must contain a \"favorites\" list of strings")
    return [validate_selector(item) for item in items]


def save_favorites(selectors: list[str], home: Path | None = None) -> list[str]:
    favorites = list(dict.fromkeys(validate_selector(selector) for selector in selectors))
    path = favorites_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps({"version": 1, "favorites": favorites}, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return favorites


def expand_favorites(selectors: list[str], favorites: list[str]) -> list[str]:
    expanded: list[str] = []
    for selector in selectors:
        expanded.extend(favorites if selector == FAVORITES_SELECTOR else [selector])
    return list(dict.fromkeys(expanded))
