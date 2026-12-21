"""Find the MCP servers that the Claude Desktop app adds to its sessions.

Desktop hands its own servers and claude.ai connectors to Claude Code directly,
so a terminal session never sees them. Their names are in the session logs
that Claude Code writes under ~/.claude/projects. Only tool names and token
counts are read from those logs.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterator

_MAX_SESSIONS = 10
_UUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
_REPORT_ROW = re.compile(r"^\|\s*(mcp__\S+)\s*\|\s*(\S+)\s*\|\s*[~<]?\s*([0-9.]+)(k?)\s*\|", re.MULTILINE)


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


def desktop_servers(home: Path | None = None) -> dict[str, dict[str, Any]]:
    """Return {server: {"tools": [...], "tokens": int | None}} from recent Desktop sessions."""
    servers: dict[str, dict[str, Any]] = {}

    def record_tool(server: str, tool: str) -> None:
        tools = servers.setdefault(server, {"tools": [], "tokens": None})["tools"]
        if tool and tool not in tools:
            tools.append(tool)

    for path in _recent_logs(home or Path.home()):
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if "mcp__" not in line:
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
            totals: dict[str, float] = {}
            for name, server, value, thousands in _REPORT_ROW.findall(content):
                record_tool(server, name[len(f"mcp__{server}__"):])
                totals[server] = totals.get(server, 0) + float(value) * (1000 if thousands else 1)
            for server, total in totals.items():
                servers[server]["tokens"] = max(servers[server]["tokens"] or 0, round(total))
    return servers
