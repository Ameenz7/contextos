from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .measure import measure_inventory
from .models import Capability, Inventory
from .profiles import Profile, select_capabilities

_MAX_PROMPT_CHARS = 1_000_000


def build_launch_plan(profile: Profile, inventory: Inventory, command: str) -> dict[str, Any]:
    selected = select_capabilities(inventory, profile)
    return {
        "version": 1,
        "profile": profile.to_dict(),
        "selected_capabilities": [capability.to_dict() for capability in selected],
        "measurements": measure_inventory(inventory, selected),
        "command": command,
    }


def default_run_dir(profile_name: str, cwd: Path | None = None) -> Path:
    cwd = cwd or Path.cwd()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return cwd / ".contextos" / "runs" / f"{timestamp}-{profile_name}"


def prepare_run_dir(run_dir: Path) -> Path:
    """Create a private run directory and return the path for its manifest."""
    run_dir.mkdir(parents=True, exist_ok=True)
    run_dir.chmod(0o700)
    return run_dir / "manifest.json"


def session_environment(profile_name: str, manifest: Path) -> dict[str, str]:
    return {
        **os.environ,
        "CONTEXTOS_PROFILE": profile_name,
        "CONTEXTOS_MANIFEST": str(manifest),
        "CONTEXTOS_RUN_DIR": str(manifest.parent),
    }


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"could not read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def _profile_from_dict(data: dict[str, Any]) -> Profile:
    return Profile(
        name=data["name"],
        description=data.get("description", ""),
        include=list(data.get("include", [])),
        exclude=list(data.get("exclude", [])),
    )


def _capability_from_dict(data: dict[str, Any]) -> Capability:
    return Capability(**data)


def is_unrestricted(profile: Profile) -> bool:
    return "*" in profile.include and not profile.exclude


def _allows_bundled_skills(profile: Profile) -> bool:
    return "*" in profile.include or "bundled:*" in profile.include

def _selects_all_plugins(profile: Profile) -> bool:
    includes_all = "*" in profile.include or "plugin:*" in profile.include
    excludes_plugins = any(selector.startswith("plugin:") for selector in profile.exclude)
    return includes_all and not excludes_plugins


def _selected_plugin_names(selected: list[Capability]) -> set[str]:
    names: set[str] = set()
    for capability in selected:
        if capability.kind != "plugin":
            continue
        names.add(capability.name)
        plugin_id = capability.details.get("id")
        if isinstance(plugin_id, str):
            names.add(plugin_id)
    return names


def _plugin_overrides(
    profile: Profile,
    selected: list[Capability],
    plugin_entries: list[dict[str, Any]],
) -> dict[str, bool]:
    if not plugin_entries:
        return {}
    selected_names = _selected_plugin_names(selected)
    select_all = _selects_all_plugins(profile)
    overrides: dict[str, bool] = {}
    for entry in plugin_entries:
        plugin_id = entry.get("id")
        if not isinstance(plugin_id, str):
            continue
        if plugin_id.startswith("cc-plugin-") or plugin_id.endswith("@builtin"):
            continue
        name = plugin_id.split("@", 1)[0]
        overrides[plugin_id] = select_all or name in selected_names or plugin_id in selected_names
    return overrides


def _list_plugin_entries(executable: str) -> list[dict[str, Any]]:
    if not shutil.which(executable):
        return []
    try:
        result = subprocess.run(
            [executable, "plugin", "list", "--json"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"could not inspect plugins with {executable}: {exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise ValueError(f"could not inspect plugins with {executable}: {detail}")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        try:
            data = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        except json.JSONDecodeError as exc:
            raise ValueError(f"could not parse plugin list from {executable}: {exc}") from exc
    if not isinstance(data, list):
        raise ValueError(f"could not parse plugin list from {executable}")
    return [entry for entry in data if isinstance(entry, dict)]


def render_base_argv(command: str, profile_name: str, manifest: Path) -> list[str]:
    values = {
        "profile": profile_name,
        "manifest": str(manifest),
        "run_dir": str(manifest.parent),
    }
    try:
        rendered = command.format(**values)
    except KeyError as exc:
        raise ValueError(f"unknown command placeholder: {exc}") from exc
    argv = shlex.split(rendered)
    if not argv:
        raise ValueError("launch command is empty")
    return argv


def _replace_plugin_root(value: Any, plugin_root: Path) -> Any:
    if isinstance(value, str):
        return value.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin_root))
    if isinstance(value, list):
        return [_replace_plugin_root(item, plugin_root) for item in value]
    if isinstance(value, dict):
        return {key: _replace_plugin_root(item, plugin_root) for key, item in value.items()}
    return value


def _extract_mcp_config(capability: Capability) -> Any:
    if not capability.path:
        raise ValueError(f"MCP server {capability.name!r} has no config path")
    data = _read_json(Path(capability.path))
    for key in ("mcpServers", "mcp_servers"):
        servers = data.get(key)
        if isinstance(servers, dict) and capability.name in servers:
            config = servers[capability.name]
            plugin_root = capability.details.get("plugin_root")
            if isinstance(plugin_root, str):
                config = _replace_plugin_root(config, Path(plugin_root))
            return config
    raise ValueError(f"could not read MCP server config for {capability.name!r}")


def _hook_groups(capability: Capability) -> list[dict[str, Any]]:
    if not capability.path:
        return []
    data = _read_json(Path(capability.path))
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return []
    groups = hooks.get(capability.name, [])
    if not isinstance(groups, list):
        return []
    return [group for group in groups if isinstance(group, dict)]


def _copy_skill(capability: Capability, session_plugin: Path) -> None:
    if not capability.path:
        raise ValueError(f"skill {capability.name!r} has no path")
    source = Path(capability.path).parent
    destination = session_plugin / "skills" / capability.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)


def _copy_markdown(capability: Capability, destination: Path) -> None:
    if not capability.path:
        raise ValueError(f"{capability.kind} {capability.name!r} has no path")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(capability.path, destination)


def _deduplicate_components(capabilities: list[Capability]) -> list[Capability]:
    priority = {"project": 3, "user": 2, "plugin": 1}
    selected: dict[tuple[str, str], Capability] = {}
    for capability in capabilities:
        key = (capability.kind, capability.name)
        current = selected.get(key)
        if current is None or priority.get(capability.scope, 0) > priority.get(current.scope, 0):
            selected[key] = capability
    return list(selected.values())


def _build_session_plugin(
    selected: list[Capability],
    profile: Profile,
    session_dir: Path,
) -> Path | None:
    selected_plugin_names = _selected_plugin_names(selected)
    components: list[Capability] = []
    for capability in selected:
        if capability.kind in {"skill", "command", "agent"}:
            parent_plugin = capability.details.get("plugin")
            if isinstance(parent_plugin, str) and parent_plugin in selected_plugin_names:
                continue
            components.append(capability)
        elif capability.kind == "hook":
            components.append(capability)
    components = _deduplicate_components(components)
    if not components:
        return None
    session_dir.mkdir(parents=True, exist_ok=True)
    safe_profile = "".join(character if character.isalnum() or character in "-_" else "-" for character in profile.name)
    write_json(
        session_dir / ".claude-plugin" / "plugin.json",
        {
            "name": f"contextos-session-{safe_profile}",
            "displayName": f"ContextOS session {profile.name}",
            "version": "1.0.0",
            "description": f"Session-only capabilities selected by the ContextOS {profile.name} profile.",
            "author": {"name": "ContextOS"},
            "defaultEnabled": True,
        },
    )
    hooks_config: dict[str, Any] = {"hooks": {}}
    for capability in components:
        if capability.kind == "skill":
            _copy_skill(capability, session_dir)
        elif capability.kind == "command":
            _copy_markdown(capability, session_dir / "commands" / f"{capability.name}.md")
        elif capability.kind == "agent":
            _copy_markdown(capability, session_dir / "agents" / f"{capability.name}.md")
        elif capability.kind == "hook":
            groups = _hook_groups(capability)
            if groups:
                hooks_config["hooks"].setdefault(capability.name, []).extend(groups)
    if hooks_config["hooks"]:
        write_json(session_dir / "hooks" / "hooks.json", hooks_config)
    return session_dir


def _build_mcp_config(selected: list[Capability], run_dir: Path) -> Path | None:
    servers: dict[str, Any] = {}
    for capability in selected:
        if capability.kind == "mcp_server":
            servers[capability.name] = _extract_mcp_config(capability)
    if not servers:
        return None
    path = run_dir / "mcp.json"
    write_json(path, {"mcpServers": servers})
    return path


def _prompt_contents(capabilities: list[Capability]) -> str:
    chunks: list[str] = []
    for capability in capabilities:
        if not capability.path:
            continue
        path = Path(capability.path)
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="ignore")
            chunks.append(f"# {capability.name}\n\n{text}")
        elif path.is_dir():
            for file in sorted(path.rglob("*")):
                if file.is_file() and file.suffix in {".md", ".txt"}:
                    text = file.read_text(encoding="utf-8", errors="ignore")
                    relative = file.relative_to(path)
                    chunks.append(f"# {capability.name}/{relative}\n\n{text}")
    return "\n\n".join(chunks)


def _build_prompt_file(selected: list[Capability], run_dir: Path) -> Path | None:
    capabilities = [
        capability
        for capability in selected
        if capability.kind in {"instruction", "knowledge"}
    ]
    if not capabilities:
        return None
    content = _prompt_contents(capabilities)
    if len(content) > _MAX_PROMPT_CHARS:
        raise ValueError("selected instructions and knowledge exceed the launch prompt size limit")
    path = run_dir / "instructions.md"
    path.write_text(content, encoding="utf-8")
    path.chmod(0o600)
    return path


def materialize_launch_plan(
    plan: dict[str, Any],
    run_dir: Path,
    plugin_entries: list[dict[str, Any]] | None = None,
    require_enforcement: bool = False,
) -> tuple[Path, list[str], dict[str, str]]:
    manifest = prepare_run_dir(run_dir)
    profile = _profile_from_dict(plan["profile"])
    selected = [_capability_from_dict(item) for item in plan["selected_capabilities"]]
    base_argv = render_base_argv(plan["command"], profile.name, manifest)
    warnings: list[str] = []
    if plugin_entries is None:
        if shutil.which(base_argv[0]) is None:
            plugin_entries = []
            warnings.append(
                f"Claude Code executable not found: {base_argv[0]}; installed plugin selection was not introspected"
            )
        else:
            try:
                plugin_entries = _list_plugin_entries(base_argv[0])
            except ValueError as exc:
                plugin_entries = []
                warnings.append(str(exc))
    if require_enforcement and warnings:
        raise ValueError("; ".join(warnings))
    enforcement_args: list[str] = []
    launch_details: dict[str, Any] = {}
    if not is_unrestricted(profile):
        settings: dict[str, Any] = {"autoMemoryEnabled": False}
        if not _allows_bundled_skills(profile):
            settings["disableBundledSkills"] = True
        overrides = _plugin_overrides(profile, selected, plugin_entries)
        if overrides:
            settings["enabledPlugins"] = overrides
        settings_path = run_dir / "settings.json"
        write_json(settings_path, settings)
        enforcement_args.extend(["--setting-sources", "", "--settings", str(settings_path)])
        launch_details["settings"] = str(settings_path)
        plugin_dirs: list[Path] = []
        for capability in selected:
            if capability.kind == "plugin" and capability.path and Path(capability.path).is_dir():
                plugin_dirs.append(Path(capability.path))
        session_plugin = _build_session_plugin(selected, profile, run_dir / "session-plugin")
        if session_plugin is not None:
            plugin_dirs.append(session_plugin)
            launch_details["session_plugin"] = str(session_plugin)
        for plugin_dir in plugin_dirs:
            enforcement_args.extend(["--plugin-dir", str(plugin_dir)])
        if plugin_dirs:
            launch_details["plugin_dirs"] = [str(path) for path in plugin_dirs]
        # --setting-sources "" does not cover MCP servers stored in ~/.claude.json
        # or claude.ai connectors; strict mode limits MCP to --mcp-config.
        enforcement_args.append("--strict-mcp-config")
        mcp_config = _build_mcp_config(selected, run_dir)
        if mcp_config is not None:
            enforcement_args.extend(["--mcp-config", str(mcp_config)])
            launch_details["mcp_config"] = str(mcp_config)
        prompt_file = _build_prompt_file(selected, run_dir)
        if prompt_file is not None:
            enforcement_args.extend(["--append-system-prompt-file", str(prompt_file)])
            launch_details["prompt_file"] = str(prompt_file)
    argv = [base_argv[0], *enforcement_args, *base_argv[1:]]
    env = session_environment(profile.name, manifest)
    if "settings" in launch_details:
        env["CONTEXTOS_SETTINGS"] = launch_details["settings"]
    if "session_plugin" in launch_details:
        env["CONTEXTOS_SESSION_PLUGIN"] = launch_details["session_plugin"]
    if "mcp_config" in launch_details:
        env["CONTEXTOS_MCP_CONFIG"] = launch_details["mcp_config"]
    if "prompt_file" in launch_details:
        env["CONTEXTOS_PROMPT_FILE"] = launch_details["prompt_file"]
    plan["launch"] = {"argv": argv, "details": launch_details}
    plan["enforcement_warnings"] = warnings
    write_json(manifest, plan)
    return manifest, argv, env


def execute_launch_plan(argv: list[str], env: dict[str, str]) -> int:
    return subprocess.run(argv, env=env, check=False).returncode
