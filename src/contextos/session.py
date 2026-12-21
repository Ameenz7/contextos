from __future__ import annotations

import sys

from .discovery import discover
from .models import Inventory

_KIND_LABELS = (
    ("skill", "skills"),
    ("command", "commands"),
    ("agent", "agents"),
    ("mcp_server", "MCP servers"),
    ("plugin", "plugins"),
    ("hook", "hooks"),
    ("instruction", "instructions"),
    ("knowledge", "knowledge items"),
)


def build_session_summary(inventory: Inventory) -> str:
    counts = ", ".join(
        f"{label}={len(inventory.by_kind(kind))}"
        for kind, label in _KIND_LABELS
    )
    instructions = [capability.name for capability in inventory.by_kind("instruction")]
    instruction_summary = ", ".join(instructions) if instructions else "none discovered"
    return "\n".join(
        (
            f"ContextOS inventory: {counts}.",
            f"ContextOS project instructions: {instruction_summary}.",
            "ContextOS: run /contextos:context or `contextos measure` for details.",
        )
    )


def main() -> int:
    if not sys.stdin.isatty():
        sys.stdin.read()
    try:
        print(build_session_summary(discover()))
    except Exception as exc:
        print(f"ContextOS session hook failed: {exc}", file=sys.stderr)
    return 0
