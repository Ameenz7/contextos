"""Apply a profile to pi's user settings, so every new pi session starts lean.

pi has no switch for a whole profile, so unselected resources are turned off one
by one: package resources with package filters, the user's own files with `-path`
entries, and MCP servers with `enabled: false`. `reset` undoes only those edits
and keeps anything else that changed in the meantime, such as new packages.
"""

from __future__ import annotations

import copy
import os
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import user_config_dir
from .files import read_json_object, write_json_atomic
from .launch import is_unrestricted
from .models import Capability, Inventory
from .pi_bench import run_pi_probe
from .pi_discovery import (
    MCP_EXTENSION,
    RESOURCE_KINDS,
    ConfigRoot,
    agent_dir,
    mcp_servers,
    package_capabilities,
    package_entries,
    user_resources,
)
from .pi_resources import package_location, string_list
from .profiles import Profile, mentions_kind, select_capabilities

# Keep /contextos available, so a profile can be undone from inside pi.
_KEPT_PACKAGES = {"contextos", "pi-contextos"}  # the git and npm names


@dataclass
class _Plan:
    settings: dict[str, Any]
    mcp: dict[str, Any]
    undo: dict[str, Any]
    off: list[str]


def pi_state_path(home: Path) -> Path:
    return user_config_dir(home) / "applied-pi.json"


def read_pi_state(home: Path) -> dict[str, Any] | None:
    path = pi_state_path(home)
    return read_json_object(path) if path.is_file() else None


def apply_pi_profile(
    profile: Profile,
    home: Path | None = None,
    dry_run: bool = False,
    measure: bool = True,
    timeout: float = 120,
) -> dict[str, Any]:
    home = home or Path.home()
    agent = agent_dir(home)
    state = read_pi_state(home)
    if state and state["agent_dir"] != str(agent):
        raise ValueError(f"profile {state['profile']} is applied to {state['agent_dir']}; reset it first")
    result = {"profile": profile.name, "target": "pi", "settings_path": str(agent / "settings.json"), "dry_run": dry_run}
    if is_unrestricted(profile):
        if not dry_run:
            reset_pi_profile(home)
        return {**result, "off": [], "reset_only": True}
    # Plan from the settings as they were before any earlier apply, so an error changes nothing.
    settings, mcp = _read_config(agent)
    if state:
        _undo_edits(settings, mcp, state["undo"], agent, home)
    plan = _plan(profile, ConfigRoot("user", agent, settings, mcp), home)
    result["off"] = plan.off
    if dry_run:
        return result
    reset_pi_profile(home)
    before = _measure(timeout) if measure else {}
    _write_plan(profile, plan, agent, home)
    after = _measure(timeout) if measure else {}
    return {**result, "before": before, "after": after}


def reset_pi_profile(home: Path | None = None) -> dict[str, Any] | None:
    """Undo a previous apply. Returns the state that was undone, or None."""
    home = home or Path.home()
    state = read_pi_state(home)
    if state is None:
        return None
    agent = Path(state["agent_dir"])
    settings, mcp = _read_config(agent)
    _undo_edits(settings, mcp, state["undo"], agent, home)
    _write_config(agent, settings, mcp)
    pi_state_path(home).unlink()
    return state


def _read_config(agent: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    return read_json_object(agent / "settings.json"), read_json_object(agent / "mcp.json")


def _write_config(agent: Path, settings: dict[str, Any], mcp: dict[str, Any]) -> None:
    for name, data in (("settings.json", settings), ("mcp.json", mcp)):
        path = agent / name
        if data != read_json_object(path):
            write_json_atomic(path, data)


def _write_plan(profile: Profile, plan: _Plan, agent: Path, home: Path) -> None:
    backup = _back_up(agent, home)
    # The state goes first: undoing edits that were never made is harmless, losing the undo is not.
    write_json_atomic(
        pi_state_path(home),
        {
            "version": 1,
            "profile": profile.name,
            "applied_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "agent_dir": str(agent),
            "settings_path": str(agent / "settings.json"),
            "backup": str(backup),
            "undo": plan.undo,
            "off": plan.off,
        },
    )
    _write_config(agent, plan.settings, plan.mcp)


def _back_up(agent: Path, home: Path) -> Path:
    """Copy the files that apply edits, as a last resort if `reset` can't be used."""
    backup = user_config_dir(home) / "pi-backup"
    backup.mkdir(parents=True, exist_ok=True)
    backup.chmod(0o700)
    for name in ("settings.json", "mcp.json"):
        (backup / name).unlink(missing_ok=True)
        if (agent / name).is_file():
            shutil.copy2(agent / name, backup / name)
    return backup


def _measure(timeout: float) -> dict[str, Any]:
    """Estimate a new session's size. A failed measurement must not stop apply halfway."""
    try:
        return {"session_start_tokens": run_pi_probe(["pi"], dict(os.environ), timeout)["total_tokens"]}
    except ValueError as exc:
        return {"error": str(exc)}


def _plan(profile: Profile, user: ConfigRoot, home: Path) -> _Plan:
    resources = list(user_resources(user, home))
    packages = [list(package_capabilities(user, entry, home)) for entry in package_entries(user.settings)]
    servers = list(mcp_servers(user))
    everything = [*resources, *(item for package in packages for item in package), *servers]
    kept = {id(item) for item in select_capabilities(Inventory(everything), profile)}

    plan = _Plan(copy.deepcopy(user.settings), copy.deepcopy(user.mcp), {}, [])
    _turn_off_packages(plan, packages, kept)
    _turn_off_resources(plan, [item for item in resources if id(item) not in kept], user.path)
    if mentions_kind(profile, "mcp_server"):
        _turn_off_servers(plan, [server.name for server in servers if id(server) not in kept])
    else:
        _turn_off_mcp(plan, servers)
    return plan


def _turn_off_packages(plan: _Plan, packages: list[list[Capability]], kept: set[int]) -> None:
    originals = []
    for index, capabilities in enumerate(packages):
        if not capabilities or capabilities[0].name in _KEPT_PACKAGES:
            continue
        package, *resources = capabilities
        dropped = [item for item in resources if id(item) not in kept]
        is_kept = id(package) in kept or len(dropped) < len(resources)
        if is_kept and not dropped:
            continue
        original = plan.settings["packages"][index]
        plan.settings["packages"][index] = _filter_package(original, package, resources, dropped)
        originals.append(original)
        plan.off += [_selector(item) for item in dropped] if is_kept else [_selector(package)]
    if originals:
        plan.undo["packages"] = originals


def _filter_package(entry: Any, package: Capability, resources: list[Capability], dropped: list[Capability]) -> dict[str, Any]:
    filtered = dict(entry) if isinstance(entry, dict) else {"source": entry}
    for resource_type, kind in RESOURCE_KINDS.items():
        available = [item for item in resources if item.kind == kind]
        excluded = [item for item in dropped if item.kind == kind]
        if len(excluded) == len(available):
            # Also covers types without resources: pi would otherwise look for undeclared ones.
            filtered[resource_type] = []
        elif excluded:
            paths = [_exclusion(item, Path(package.path or "")) for item in excluded]
            filtered[resource_type] = string_list(filtered.get(resource_type)) + paths
    return filtered


def _turn_off_resources(plan: _Plan, dropped: list[Capability], agent: Path) -> None:
    for resource_type, kind in RESOURCE_KINDS.items():
        excluded = [item for item in dropped if item.kind == kind]
        _add_entries(plan, resource_type, [_exclusion(item, agent) for item in excluded])
        plan.off += [_selector(item) for item in excluded]


def _turn_off_servers(plan: _Plan, names: list[str]) -> None:
    for name in names:
        config = plan.mcp["mcpServers"][name]
        plan.undo.setdefault("mcp_servers", {})[name] = {key: config[key] for key in ("enabled",) if key in config}
        config["enabled"] = False
        plan.off.append(f"mcp_server:{name}")


def _turn_off_mcp(plan: _Plan, servers: list[Capability]) -> None:
    """Turn off MCP support itself, which also covers servers that projects configure."""
    _add_entries(plan, "extensions", [f"-{MCP_EXTENSION}"])
    plan.off += [_selector(server) for server in servers]


def _add_entries(plan: _Plan, key: str, entries: list[str]) -> None:
    current = plan.settings.get(key)
    added = [entry for entry in entries if entry not in string_list(current)]
    if not added:
        return
    undo = plan.undo.setdefault("entries", {}).setdefault(key, {"existed": key in plan.settings, "added": []})
    undo["added"] += added
    plan.settings[key] = (current if isinstance(current, list) else []) + added


def _exclusion(capability: Capability, base: Path) -> str:
    path = Path(capability.path or "")
    return f"-{(path.relative_to(base) if path.is_relative_to(base) else path).as_posix()}"


def _selector(capability: Capability) -> str:
    return f"{capability.kind}:{capability.name}"


def _undo_edits(settings: dict[str, Any], mcp: dict[str, Any], undo: dict[str, Any], agent: Path, home: Path) -> None:
    for key, edit in undo.get("entries", {}).items():
        if isinstance(settings.get(key), list):
            settings[key] = [entry for entry in settings[key] if entry not in edit["added"]]
            if not settings[key] and not edit["existed"]:
                del settings[key]
    _restore_packages(settings, undo.get("packages", []), agent, home)
    servers = mcp.get("mcpServers")
    for name, previous in undo.get("mcp_servers", {}).items():
        if isinstance(servers, dict) and isinstance(servers.get(name), dict):
            servers[name].pop("enabled", None)
            servers[name].update(previous)


def _restore_packages(settings: dict[str, Any], originals: list[Any], agent: Path, home: Path) -> None:
    """Restore each entry's filters. Its source stays current, since the version may have changed."""

    def location(entry: Any) -> Path | None:
        source = entry.get("source") if isinstance(entry, dict) else entry
        return package_location(source, agent, home)[1] if isinstance(source, str) else None

    by_location = {location(original): original for original in originals}
    entries = package_entries(settings)
    for index, entry in enumerate(entries):
        original = by_location.get(location(entry))
        if original is not None and isinstance(entry, dict):
            entries[index] = {**original, "source": entry["source"]} if isinstance(original, dict) else entry["source"]
