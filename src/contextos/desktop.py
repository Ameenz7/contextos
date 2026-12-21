"""Find what the Claude Desktop app adds to its sessions.

Desktop hands its own servers and claude.ai connectors to Claude Code directly,
so a terminal session never sees them. Their names are in the session logs
that Claude Code writes under ~/.claude/projects. Only names and token counts
are read from those logs. Desktop also loads the account's plugins itself, and
has some built-in skills that the terminal does not.

Lean sessions no longer mention what was turned off, so everything seen is
remembered in ~/.config/contextos/desktop-seen.json.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Iterator

from .config import user_config_dir

_MAX_SESSIONS = 30
_UUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
_REPORT_ROW = re.compile(r"^\|\s*(mcp__\S+)\s*\|\s*(\S+)\s*\|\s*[~<]?\s*([0-9.]+)(k?)\s*\|", re.MULTILINE)

_SKILL_ROW = re.compile(r"^\|\s*([^|\s]+)\s*\|\s*([^|]+?)\s*\|\s*[~<]?\s*[0-9.]+k?\s*\|", re.MULTILINE)
_PLUGIN_SOURCE = re.compile(r"^Plugin \((.+)\)$")


def is_connector_id(server: str) -> bool:
    """Desktop names claude.ai connectors by UUID."""
    return bool(_UUID.match(server))


def is_scratch_folder(path: Path) -> bool:
    """Desktop sessions started without a folder each get a new scratch folder."""
    return "scratch-workspaces" in path.parts


def _is_desktop_log(path: Path) -> bool:
    with path.open(encoding="utf-8", errors="replace") as handle:
        for _, line in zip(range(60), handle):
            if '"entrypoint":"claude-desktop"' in line.replace(" ", ""):
                return True
    return False


def _recent_logs(home: Path) -> Iterator[Path]:
    dated = []
    for path in (home / ".claude" / "projects").glob("*/*.jsonl"):
        try:
            dated.append((path.stat().st_mtime, path))
        except OSError:
            continue
    found = 0
    for _, path in sorted(dated, reverse=True)[:200]:
        try:
            desktop = _is_desktop_log(path)
        except OSError:
            continue
        if desktop:
            yield path
            found += 1
            if found == _MAX_SESSIONS:
                return


def _tool_names(record: dict[str, Any]) -> Iterator[str]:
    attachment = record.get("attachment")
    if not isinstance(attachment, dict):
        return
    for key in ("addedNames", "leadingTools", "inlineTools"):
        entries = attachment.get(key)
        for entry in entries if isinstance(entries, list) else []:
            name = entry.get("name") if isinstance(entry, dict) else entry
            if isinstance(name, str) and name.startswith("mcp__"):
                yield name


def _seen_path(home: Path) -> Path:
    return user_config_dir(home) / "desktop-seen.json"


def _load_seen(home: Path) -> dict[str, Any]:
    seen: dict[str, Any] = {"servers": {}, "plugins": [], "skills": []}
    try:
        data = json.loads(_seen_path(home).read_text(encoding="utf-8"))
        for name, details in data["servers"].items():
            seen["servers"][str(name)] = {"tools": list(details["tools"]), "tokens": details["tokens"]}
        seen["plugins"] = [str(name) for name in data["plugins"]]
        seen["skills"] = [str(name) for name in data["skills"]]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # A cache only: start again from the logs.
        return {"servers": {}, "plugins": [], "skills": []}
    return seen


def desktop_inventory(
    home: Path | None = None,
    remember: bool = False,
    known: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """What Desktop adds: servers {name: {tools, tokens}}, plugin names and built-in skill names."""
    home = home or Path.home()
    seen = _load_seen(home)
    servers: dict[str, dict[str, Any]] = {**(known or {}), **seen["servers"]}
    plugins = set(seen["plugins"])
    skills = set(seen["skills"])

    def record_tool(server: str, tool: str) -> None:
        tools = servers.setdefault(server, {"tools": [], "tokens": None})["tools"]
        if tool and tool not in tools:
            tools.append(tool)

    for path in _recent_logs(home):
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if "mcp__" not in line and "Context Usage" not in line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict):
                continue
            for name in _tool_names(record):
                server, _, tool = name[len("mcp__"):].partition("__")
                record_tool(server, tool)
            content = record.get("content")
            if record.get("type") != "system" or not isinstance(content, str) or "Context Usage" not in content:
                continue
            _, _, skill_table = content.partition("### Skills")
            for name, source in _SKILL_ROW.findall(skill_table):
                plugin = _PLUGIN_SOURCE.match(source)
                if plugin:
                    plugins.add(plugin.group(1))
                elif source == "Built-in":
                    skills.add(name)
            totals: dict[str, float] = {}
            for name, server, value, thousands in _REPORT_ROW.findall(content):
                record_tool(server, name[len(f"mcp__{server}__"):])
                totals[server] = totals.get(server, 0) + float(value) * (1000 if thousands else 1)
            for server, total in totals.items():
                servers[server]["tokens"] = max(servers[server]["tokens"] or 0, round(total))
    result = {"servers": servers, "plugins": sorted(plugins), "skills": sorted(skills)}
    if remember and (servers or plugins or skills):
        path = _seen_path(home)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    return result


def desktop_servers(home: Path | None = None) -> dict[str, dict[str, Any]]:
    return desktop_inventory(home)["servers"]
