"""Apply a profile through Claude Code settings files.

`launch` needs CLI flags, which the Claude Desktop app cannot pass. Desktop
does read the same settings files as the CLI, so `apply` writes a profile into
them instead: unselected plugins are disabled, unselected skills are turned off
with `skillOverrides`, unselected MCP servers are denied, and claude.ai
connectors are turned off. Servers that the Desktop app injects ignore those
MCP settings, so their tools are removed with `permissions.deny` rules. Every new session that reads those settings, in
the terminal or in Desktop, starts lean. `reset` restores exactly the entries
`apply` changed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .bench import loaded_tokens, parse_context_report, parse_token_count
from .config import user_config_dir
from .desktop import desktop_inventory, is_connector_id, is_scratch_folder
from .discovery import discover
from .launch import _is_unrestricted, _list_plugin_entries
from .models import Capability, Inventory
from .profiles import Profile, select_capabilities

SCOPES = ("project", "user")
_CONNECTOR_PREFIX = "claude_ai_"
_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|")
_KEEP_PLUGINS = {"contextos"}
# Built-in tools whose definitions load at the start of every session and that
# normal coding does not need. Core tools (Bash, Read, Edit, ...) are never listed.
_OPTIONAL_TOOLS = {
    "Artifact": 12_300,
    "ArtifactComments": None,
    "ArtifactData": None,
    "ReportFindings": 900,
    "ScheduleWakeup": 1_600,
}
# Desktop loads claude.ai's own synced skills as this plugin.
_SYNCED_SKILLS_PLUGIN = "anthropic-skills"


def parse_context_items(text: str) -> dict[str, Any]:
    """Return skills (name, source) and MCP server names from a /context report."""
    skills: list[dict[str, str]] = []
    servers: list[str] = []
    section = ""
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("###"):
            section = stripped.lstrip("#").strip().lower()
            continue
        match = _ROW.match(stripped)
        if not match or set(match.group(1)) <= {"-"}:
            continue
        first, second = match.group(1), match.group(2)
        if section == "skills" and first != "Skill":
            skills.append({"name": first, "source": second})
        elif section.startswith("mcp tools") and first != "Tool" and second not in servers:
            servers.append(second)
    return {"skills": skills, "mcp_servers": servers}


def _item_tokens(text: str) -> dict[str, int]:
    """Tokens per skill, plus the sum of each plugin's skills under `plugin:NAME`."""
    tokens: dict[str, int] = {}
    in_skills = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("###"):
            in_skills = stripped.lstrip("#").strip().lower() == "skills"
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if not in_skills or len(cells) != 3:
            continue
        try:
            value = parse_token_count(cells[2])
        except ValueError:
            continue
        plugin, separator, _ = cells[0].partition(":")
        key = f"plugin:{plugin}" if separator else cells[0]
        tokens[key] = tokens.get(key, 0) + value
    return tokens


def describe_items(capabilities: list[Capability], report_text: str) -> list[dict[str, Any]]:
    tokens = _item_tokens(report_text)
    return [
        {
            "selector": f"{capability.kind}:{capability.name}",
            "source": capability.scope,
            "tokens": tokens.get(f"plugin:{capability.name}" if capability.kind == "plugin" else capability.name)
            if capability.kind in {"plugin", "skill", "bundled"}
            else capability.details.get("tokens"),
            "tools": capability.details.get("tools", [])[:4],
        }
        for capability in capabilities
    ]


def available_items(
    cwd: Path | None = None,
    home: Path | None = None,
    executable: str | None = None,
    timeout: float = 120,
) -> list[dict[str, Any]]:
    """Everything that can be a favorite, including what an applied profile turned off."""
    cwd = cwd or Path.cwd()
    home = home or Path.home()
    executable = executable or find_claude()
    text = _probe(cwd, executable, timeout)
    capabilities = live_capabilities(text, _list_plugin_entries(executable), discover(home=home, cwd=cwd), _desktop_items(cwd, home, [read_state(scope, cwd, home) for scope in SCOPES]))
    items: dict[str, dict[str, Any]] = {}
    for scope in SCOPES:
        for item in (read_state(scope, cwd, home) or {}).get("off", []):
            items[item["selector"]] = item
    for item in describe_items(capabilities, text):
        items.setdefault(item["selector"], item)
    order = {"plugin": 0, "connector": 1, "mcp_server": 2, "desktop": 3, "tool": 4, "bundled": 5, "skill": 6}
    return sorted(items.values(), key=lambda item: (order.get(item["selector"].split(":", 1)[0], 9), item["selector"]))


def _desktop_items(cwd: Path, home: Path, states: list[dict[str, Any] | None], remember: bool = False) -> dict[str, Any]:
    """Desktop inventory, plus the Desktop servers that an applied profile already blocks."""
    known = {}
    for state in states:
        for item in (state or {}).get("off", []):
            kind, _, name = item["selector"].partition(":")
            if item.get("source") == "Claude Desktop" and kind in {"connector", "desktop"}:
                known[name] = {"tools": list(item.get("tools", [])), "tokens": item.get("tokens")}
    return desktop_inventory(home, remember=remember, known=known)


def settings_path(scope: str, cwd: Path, home: Path) -> Path:
    if scope == "project":
        return cwd / ".claude" / "settings.local.json"
    if scope == "user":
        return home / ".claude" / "settings.json"
    raise ValueError(f"unknown scope {scope!r}; use one of: {', '.join(SCOPES)}")


def state_path(scope: str, cwd: Path, home: Path) -> Path:
    if scope == "project":
        return cwd / ".contextos" / "applied.json"
    return user_config_dir(home) / "applied-user.json"


def _read_json_object(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON ({exc}); fix it before applying a profile") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".contextos-tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def find_claude(name: str = "claude") -> str:
    """Locate the Claude Code executable, even when PATH is minimal.

    Apps started from a desktop launcher, like Claude Desktop, often run with
    a shorter PATH than a terminal. Claude Code sessions export the path of
    their own executable as CLAUDE_CODE_EXECPATH.
    """
    found = shutil.which(name)
    if found:
        return found
    candidates = [os.environ.get("CLAUDE_CODE_EXECPATH", "")]
    home = Path.home()
    candidates += [
        str(home / ".local" / "bin" / "claude"),
        str(home / ".claude" / "local" / "claude"),
        "/opt/homebrew/bin/claude",
        "/usr/local/bin/claude",
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    raise ValueError("Claude Code executable not found; install the Claude Code CLI or add it to PATH")


def _probe(cwd: Path, executable: str, timeout: float) -> str:
    # Started from Desktop, the probe would otherwise be logged as a Desktop session.
    environment = {key: value for key, value in os.environ.items() if key != "CLAUDE_CODE_ENTRYPOINT"}
    try:
        result = subprocess.run(
            [executable, "-p", "/context"],
            cwd=cwd,
            env=environment,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"could not read /context from {executable}: {exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise ValueError(f"/context probe exited with {result.returncode}: {detail}")
    return result.stdout


def live_capabilities(
    report_text: str,
    plugin_entries: list[dict[str, Any]],
    inventory: Inventory,
    desktop: dict[str, Any] | None = None,
) -> list[Capability]:
    """Everything a session loads, as Claude Code itself reports it."""
    capabilities: list[Capability] = []
    desktop = desktop or {"servers": {}, "plugins": [], "skills": []}
    installed = {str(entry.get("id", "")).split("@", 1)[0] for entry in plugin_entries}
    for entry in plugin_entries:
        plugin_id = entry.get("id")
        if not isinstance(plugin_id, str) or not entry.get("enabled", True):
            continue
        name = plugin_id.split("@", 1)[0]
        if plugin_id.endswith("@builtin") or plugin_id.startswith("cc-plugin-") or name in _KEEP_PLUGINS:
            continue
        capabilities.append(Capability(kind="plugin", name=name, scope=str(entry.get("scope", "")), details={"id": plugin_id}))
        if plugin_id.endswith("@synced") or name in desktop["plugins"]:
            # Desktop loads account plugins from a folder, under this ID.
            capabilities[-1].details["desktop_id"] = f"{name}@inline"
    for name in desktop["plugins"]:
        if name in installed or name in _KEEP_PLUGINS or name.startswith("cc-plugin-"):
            continue
        plugin_id = f"{name}@inline"
        capabilities.append(Capability(kind="plugin", name=name, scope="Claude Desktop", details={"id": plugin_id}))
    items = parse_context_items(report_text)
    for skill in items["skills"]:
        # "plugin:skill" names belong to a plugin and follow that plugin's setting.
        if ":" in skill["name"] or skill["source"].startswith("Plugin"):
            continue
        kind = "bundled" if skill["source"].lower() == "built-in" else "skill"
        capabilities.append(Capability(kind=kind, name=skill["name"], scope=skill["source"]))
    reported = {skill["name"] for skill in items["skills"]}
    for name in desktop["skills"]:
        if name not in reported:
            capabilities.append(Capability(kind="bundled", name=name, scope="Claude Desktop"))
    servers = list(items["mcp_servers"])
    servers += [capability.name for capability in inventory.by_kind("mcp_server") if capability.name not in servers]
    for server in servers:
        if server.startswith(_CONNECTOR_PREFIX):
            continue
        capabilities.append(Capability(kind="mcp_server", name=server, scope="mcp"))
    known = {_tool_prefix(server) for server in servers}
    plugin_prefixes = tuple(f"plugin_{entry['id'].split('@', 1)[0]}_" for entry in plugin_entries if isinstance(entry.get("id"), str))
    for server, details in sorted(desktop["servers"].items()):
        # Servers of installed plugins follow that plugin's setting.
        if server in known or server.startswith(_CONNECTOR_PREFIX) or (plugin_prefixes and server.startswith(plugin_prefixes)):
            continue
        kind = "connector" if is_connector_id(server) else "desktop"
        capabilities.append(Capability(kind=kind, name=server, scope="Claude Desktop", details=details))
    capabilities.append(Capability(kind="connector", name="claude.ai", scope="claude.ai"))
    for tool, tokens in _OPTIONAL_TOOLS.items():
        capabilities.append(Capability(kind="tool", name=tool, scope="Built-in", details={"tokens": tokens}))
    return capabilities


def _tool_prefix(server: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", server)


def plan_settings(profile: Profile, capabilities: list[Capability]) -> dict[str, Any]:
    """Settings entries that turn off everything the profile does not select."""
    selected = {id(capability) for capability in select_capabilities(Inventory(capabilities=capabilities), profile)}
    if any(capability.kind == "skill" and capability.scope == "claude.ai sync" and id(capability) in selected for capability in capabilities):
        # Desktop can only load the synced skills together, as one plugin.
        selected |= {id(item) for item in capabilities if item.kind == "plugin" and item.name == _SYNCED_SKILLS_PLUGIN}
    off = [capability for capability in capabilities if id(capability) not in selected]
    changes: dict[str, Any] = {}
    plugins = {capability.details["id"]: False for capability in off if capability.kind == "plugin"}
    plugins.update({item.details["desktop_id"]: False for item in off if item.kind == "plugin" and "desktop_id" in item.details})
    if plugins:
        changes["enabledPlugins"] = plugins
    skills = {capability.name: "off" for capability in off if capability.kind in {"skill", "bundled"}}
    if skills:
        changes["skillOverrides"] = skills
    servers = [{"serverName": capability.name} for capability in off if capability.kind == "mcp_server"]
    if servers:
        changes["deniedMcpServers"] = servers
    connectors = [capability for capability in capabilities if capability.kind == "connector"]
    if connectors and not any(id(capability) in selected for capability in connectors):
        changes["disableClaudeAiConnectors"] = True
    deny = [
        f"mcp__{_tool_prefix(capability.name)}"
        for capability in off
        if capability.kind in {"mcp_server", "desktop"} or (capability.kind == "connector" and is_connector_id(capability.name))
    ]
    deny += [capability.name for capability in off if capability.kind == "tool"]
    if deny:
        changes["permissions"] = {"deny": deny}
    return changes


def _merge(settings: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """Apply changes to settings in place and return what is needed to undo them."""
    undo: dict[str, Any] = {}
    for key in ("enabledPlugins", "skillOverrides"):
        if key not in changes:
            continue
        existed = isinstance(settings.get(key), dict)
        if not existed:
            settings[key] = {}
        target = settings[key]
        previous = {}
        for name, value in changes[key].items():
            previous[name] = {"present": name in target, "value": target.get(name)}
            target[name] = value
        undo[key] = {"existed": existed, "entries": previous}
    if "deniedMcpServers" in changes:
        existed = isinstance(settings.get("deniedMcpServers"), list)
        if not existed:
            settings["deniedMcpServers"] = []
        current = settings["deniedMcpServers"]
        added = [entry for entry in changes["deniedMcpServers"] if entry not in current]
        current.extend(added)
        undo["deniedMcpServers"] = {"existed": existed, "added": added}
    if "permissions" in changes:
        permissions_existed = isinstance(settings.get("permissions"), dict)
        if not permissions_existed:
            settings["permissions"] = {}
        permissions = settings["permissions"]
        deny_existed = isinstance(permissions.get("deny"), list)
        if not deny_existed:
            permissions["deny"] = []
        rules = [rule for rule in changes["permissions"]["deny"] if rule not in permissions["deny"]]
        permissions["deny"].extend(rules)
        undo["permissions"] = {"existed": permissions_existed, "deny_existed": deny_existed, "added": rules}
    if "disableClaudeAiConnectors" in changes:
        undo["disableClaudeAiConnectors"] = {
            "present": "disableClaudeAiConnectors" in settings,
            "value": settings.get("disableClaudeAiConnectors"),
        }
        settings["disableClaudeAiConnectors"] = changes["disableClaudeAiConnectors"]
    return undo


def _unmerge(settings: dict[str, Any], undo: dict[str, Any]) -> None:
    for key in ("enabledPlugins", "skillOverrides"):
        if key not in undo or not isinstance(settings.get(key), dict):
            continue
        target = settings[key]
        for name, previous in undo[key]["entries"].items():
            if previous["present"]:
                target[name] = previous["value"]
            else:
                target.pop(name, None)
        if not target and not undo[key]["existed"]:
            del settings[key]
    if "deniedMcpServers" in undo and isinstance(settings.get("deniedMcpServers"), list):
        current = settings["deniedMcpServers"]
        for entry in undo["deniedMcpServers"]["added"]:
            if entry in current:
                current.remove(entry)
        if not current and not undo["deniedMcpServers"]["existed"]:
            del settings["deniedMcpServers"]
    permissions = settings.get("permissions")
    if "permissions" in undo and isinstance(permissions, dict):
        if isinstance(permissions.get("deny"), list):
            for rule in undo["permissions"]["added"]:
                if rule in permissions["deny"]:
                    permissions["deny"].remove(rule)
            if not permissions["deny"] and not undo["permissions"]["deny_existed"]:
                del permissions["deny"]
        if not permissions and not undo["permissions"]["existed"]:
            del settings["permissions"]
    if "disableClaudeAiConnectors" in undo:
        previous = undo["disableClaudeAiConnectors"]
        if previous["present"]:
            settings["disableClaudeAiConnectors"] = previous["value"]
        else:
            settings.pop("disableClaudeAiConnectors", None)


def read_state(scope: str, cwd: Path, home: Path) -> dict[str, Any] | None:
    path = state_path(scope, cwd, home)
    if not path.is_file():
        return None
    return _read_json_object(path)


def reset_profile(scope: str, cwd: Path | None = None, home: Path | None = None) -> dict[str, Any] | None:
    """Undo a previous apply. Returns the state that was undone, or None."""
    cwd = cwd or Path.cwd()
    home = home or Path.home()
    state = read_state(scope, cwd, home)
    if state is None:
        return None
    target = Path(state["settings_path"])
    settings = _read_json_object(target)
    _unmerge(settings, state["undo"])
    if not settings and not state.get("settings_existed", True):
        target.unlink(missing_ok=True)
    else:
        _write_json_atomic(target, settings)
    state_path(scope, cwd, home).unlink()
    return state


def _summary(report: dict[str, Any]) -> dict[str, int]:
    return {"session_start_tokens": report["total_tokens"], "loaded_tokens": loaded_tokens(report)}


def apply_profile(
    profile: Profile,
    scope: str = "project",
    cwd: Path | None = None,
    home: Path | None = None,
    executable: str | None = None,
    dry_run: bool = False,
    measure: bool = True,
    timeout: float = 120,
) -> dict[str, Any]:
    cwd = cwd or Path.cwd()
    home = home or Path.home()
    target = settings_path(scope, cwd, home)
    if scope == "project" and is_scratch_folder(cwd):
        raise ValueError(
            "this is a temporary Claude Desktop folder and every new session gets a different one, "
            "so a profile applied here would never be used. Use --scope user to apply it to every folder, "
            "or open a project folder in Desktop first"
        )
    states = [read_state(name, cwd, home) for name in SCOPES]
    if not dry_run:
        reset_profile(scope, cwd, home)
    if _is_unrestricted(profile):
        return {"profile": profile.name, "scope": scope, "settings_path": str(target), "changes": {}, "reset_only": True}
    executable = executable or find_claude()
    before_text = _probe(cwd, executable, timeout)
    plugin_entries = _list_plugin_entries(executable)
    capabilities = live_capabilities(before_text, plugin_entries, discover(home=home, cwd=cwd), _desktop_items(cwd, home, states, remember=not dry_run))
    changes = plan_settings(profile, capabilities)
    kept = {id(item) for item in select_capabilities(Inventory(capabilities=capabilities), profile)}
    off = [item for item in capabilities if id(item) not in kept]
    result: dict[str, Any] = {
        "profile": profile.name,
        "scope": scope,
        "settings_path": str(target),
        "changes": changes,
        "desktop_off": [item for item in describe_items(off, before_text) if item["source"] == "Claude Desktop" and item["selector"].startswith(("connector:", "desktop:"))],
        "dry_run": dry_run,
        "before": _summary(parse_context_report(before_text)),
    }
    if dry_run:
        return result
    settings_existed = target.exists()
    settings = _read_json_object(target)
    undo = _merge(settings, changes)
    _write_json_atomic(target, settings)
    _write_json_atomic(
        state_path(scope, cwd, home),
        {
            "version": 1,
            "profile": profile.name,
            "scope": scope,
            "applied_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "settings_path": str(target),
            "settings_existed": settings_existed,
            "undo": undo,
            "off": describe_items(off, before_text),
        },
    )
    if measure:
        result["after"] = _summary(parse_context_report(_probe(cwd, executable, timeout)))
    return result
