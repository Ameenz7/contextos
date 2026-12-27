"""Launch pi with only the resources a profile selects. Nothing in pi's settings is changed."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .files import load_json
from .launch import is_unrestricted, prepare_run_dir, render_base_argv, session_environment, write_json
from .models import Capability, Inventory
from .pi_discovery import CONTEXT_FILES, MCP_EXTENSION, agent_dir
from .profiles import Profile

_RESOURCE_FLAGS = {"extension": "--extension", "skill": "--skill", "prompt": "--prompt-template"}
_ISOLATION_FLAGS = ("--no-extensions", "--no-skills", "--no-prompt-templates")
# --no-extensions also drops pi's built-in extensions. These add no context unless the user enables them.
_KEPT_BUILTINS = ("builtin:llama.cpp", "builtin:codemode", "builtin:tool-search")


def materialize_pi_launch(
    plan: dict[str, Any],
    inventory: Inventory,
    run_dir: Path,
    home: Path | None = None,
) -> tuple[Path, list[str], dict[str, str]]:
    profile = Profile(**plan["profile"])
    selected = [Capability(**item) for item in plan["selected_capabilities"]]
    flags: list[str] = []
    if not is_unrestricted(profile):
        _require_trust(selected, Path(inventory.root), home or Path.home())
        flags = _isolation_flags(selected, inventory)
    manifest = prepare_run_dir(run_dir)
    executable, *arguments = render_base_argv(plan["command"], profile.name, manifest)
    argv = [executable, *flags, *arguments]
    write_json(manifest, {**plan, "target": "pi", "launch": {"argv": argv}})
    return manifest, argv, session_environment(profile.name, manifest)


def _isolation_flags(selected: list[Capability], inventory: Inventory) -> list[str]:
    flags = list(_ISOLATION_FLAGS)
    for builtin in _KEPT_BUILTINS:
        flags += ["--extension", builtin]
    for capability in selected:
        if capability.kind in _RESOURCE_FLAGS and capability.path:
            flags += [_RESOURCE_FLAGS[capability.kind], capability.path]
    return flags + _mcp_flags(selected, inventory) + _instruction_flags(selected, inventory)


def _mcp_flags(selected: list[Capability], inventory: Inventory) -> list[str]:
    kept = {capability.name for capability in selected if capability.kind == "mcp_server"}
    if not kept:
        return []
    flags = ["--extension", MCP_EXTENSION]
    # pi can't skip a single configured server, so hide the tools of the others.
    hidden = [server.name for server in inventory.by_kind("mcp_server") if server.name not in kept]
    if hidden:
        flags += ["--exclude-tools", ",".join(f"mcp__{re.sub(r'[^A-Za-z0-9_]', '_', name)}__*" for name in hidden)]
    return flags


def _instruction_flags(selected: list[Capability], inventory: Inventory) -> list[str]:
    kept = [capability for capability in selected if capability.kind == "instruction"]
    if len(kept) == len(inventory.by_kind("instruction")):
        return []
    flags = ["--no-context-files"]
    for capability in kept:
        # pi always loads SYSTEM.md by itself.
        if capability.path and capability.name != "SYSTEM.md":
            flags += ["--append-system-prompt", capability.path]
    return flags


def _require_trust(selected: list[Capability], cwd: Path, home: Path) -> None:
    """Refuse untrusted project resources: naming them in flags would skip pi's trust check."""
    protected = [f"{item.kind}:{item.name}" for item in selected if _needs_trust(item)]
    if protected and not _is_trusted(cwd, agent_dir(home)):
        raise ValueError(
            f"pi has not been told to trust {cwd}, but the profile selects its {', '.join(protected)}; "
            "start pi there and trust the folder first, or exclude them from the profile"
        )


def _needs_trust(capability: Capability) -> bool:
    is_from_project = "project" in (capability.scope, capability.details.get("package_scope"))
    is_context_file = capability.kind == "instruction" and capability.name in CONTEXT_FILES
    return is_from_project and not is_context_file


def _is_trusted(cwd: Path, agent: Path) -> bool:
    """Follow pi: the closest saved decision applies, then the user's default."""
    decisions = load_json(agent / "trust.json") or {}
    real_cwd = cwd.resolve()
    for directory in (real_cwd, *real_cwd.parents):
        decision = decisions.get(str(directory))
        if isinstance(decision, bool):
            return decision
    return (load_json(agent / "settings.json") or {}).get("defaultProjectTrust") == "always"
