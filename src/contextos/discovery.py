from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import Capability, Inventory

_MAX_TEXT_BYTES = 1_000_000
_INSTRUCTION_FILES = (
    "CLAUDE.md",
    "AGENTS.md",
    ".claude/CLAUDE.md",
    ".claude/instructions.md",
)
_KNOWLEDGE_PATHS = (
    "MEMORY.md",
    "MEMORY",
    ".claude/memory",
    ".contextos/knowledge",
)


def _read_text(path: Path) -> tuple[str, int]:
    size = path.stat().st_size
    with path.open("rb") as handle:
        data = handle.read(_MAX_TEXT_BYTES + 1)
    return data.decode("utf-8", errors="ignore"), size


def _frontmatter_chars(text: str) -> int:
    if not text.startswith("---"):
        return 0
    end = text.find("\n---", 3)
    if end == -1:
        return 0
    return len(text[3:end])


def _add_skills(
    capabilities: list[Capability],
    root: Path,
    scope: str,
    plugin: str | None = None,
) -> None:
    if not root.is_dir():
        return
    for skill_file in sorted(root.glob("*/SKILL.md")):
        text, size = _read_text(skill_file)
        details: dict[str, Any] = {}
        if plugin:
            details["plugin"] = plugin
        capabilities.append(
            Capability(
                kind="skill",
                name=skill_file.parent.name,
                scope=scope,
                path=str(skill_file),
                source=str(root),
                disk_bytes=size,
                metadata_chars=_frontmatter_chars(text),
                details=details,
            )
        )


def _add_commands_and_agents(capabilities: list[Capability], root: Path, scope: str) -> None:
    for kind, directory in (("command", "commands"), ("agent", "agents")):
        folder = root / directory
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.md")):
            capabilities.append(
                Capability(
                    kind=kind,
                    name=path.stem,
                    scope=scope,
                    path=str(path),
                    source=str(folder),
                    disk_bytes=path.stat().st_size,
                )
            )


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _discover_mcp_and_hooks(capabilities: list[Capability], home: Path, cwd: Path) -> None:
    settings_files = (
        ("user", home / ".claude.json"),
        ("project", cwd / ".claude" / "settings.json"),
        ("project", cwd / ".mcp.json"),
        ("project", cwd / ".claude" / "mcp.json"),
    )
    for scope, path in settings_files:
        data = _load_json(path)
        if data is None:
            continue
        servers = data.get("mcpServers")
        if isinstance(servers, dict):
            for name in sorted(servers):
                capabilities.append(
                    Capability(
                        kind="mcp_server",
                        name=name,
                        scope=scope,
                        path=str(path),
                        source="mcp_config",
                        details={"config": str(path)},
                    )
                )
        hooks = data.get("hooks")
        if isinstance(hooks, dict):
            for event in sorted(hooks):
                capabilities.append(
                    Capability(
                        kind="hook",
                        name=event,
                        scope=scope,
                        path=str(path),
                        source="settings",
                        details={"event": event, "config": str(path)},
                    )
                )


def _discover_plugins(capabilities: list[Capability], home: Path, cwd: Path) -> None:
    roots = (
        ("user", home / ".claude" / "plugins"),
        ("project", cwd / ".claude" / "plugins"),
    )
    for scope, root in roots:
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if child.is_dir() and child.name != "cache":
                capabilities.append(
                    Capability(
                        kind="plugin",
                        name=child.name,
                        scope=scope,
                        path=str(child),
                        source=str(root),
                    )
                )


def _discover_instructions(capabilities: list[Capability], cwd: Path) -> None:
    for relative in _INSTRUCTION_FILES:
        path = cwd / relative
        if path.is_file():
            capabilities.append(
                Capability(
                    kind="instruction",
                    name=relative,
                    scope="project",
                    path=str(path),
                    source="project_instructions",
                    disk_bytes=path.stat().st_size,
                )
            )


def _directory_size(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    if not path.is_dir():
        return 0
    total = 0
    for child in path.rglob("*"):
        if child.is_file():
            total += child.stat().st_size
    return total


def _discover_knowledge(capabilities: list[Capability], cwd: Path) -> None:
    for relative in _KNOWLEDGE_PATHS:
        path = cwd / relative
        if path.exists():
            capabilities.append(
                Capability(
                    kind="knowledge",
                    name=relative,
                    scope="project",
                    path=str(path),
                    source="project_knowledge",
                    disk_bytes=_directory_size(path),
                )
            )


def discover(home: Path | None = None, cwd: Path | None = None) -> Inventory:
    home = home or Path.home()
    cwd = cwd or Path.cwd()
    capabilities: list[Capability] = []
    _add_skills(capabilities, home / ".claude" / "skills", "user")
    _add_skills(capabilities, cwd / ".claude" / "skills", "project")
    _add_commands_and_agents(capabilities, home / ".claude", "user")
    _add_commands_and_agents(capabilities, cwd / ".claude", "project")
    for plugins_root in (home / ".claude" / "plugins", cwd / ".claude" / "plugins"):
        if plugins_root.is_dir():
            for plugin_dir in sorted(plugins_root.iterdir()):
                if plugin_dir.is_dir() and plugin_dir.name != "cache":
                    _add_skills(
                        capabilities,
                        plugin_dir / "skills",
                        "plugin",
                        plugin_dir.name,
                    )
    _discover_mcp_and_hooks(capabilities, home, cwd)
    _discover_plugins(capabilities, home, cwd)
    _discover_instructions(capabilities, cwd)
    _discover_knowledge(capabilities, cwd)
    return Inventory(
        capabilities=capabilities,
        unmeasurable=[
            {
                "component": "claude_system_prompt",
                "reason": "not exposed by Claude Code",
            },
            {
                "component": "server_side_prompt_cache",
                "reason": "not exposed by Claude Code",
            },
            {
                "component": "conversation_history_and_tool_results",
                "reason": "session-scoped and not inventoried",
            },
        ],
        root=str(cwd),
    )
