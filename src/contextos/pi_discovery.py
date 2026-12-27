"""Inventory what pi loads into a session."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import Any

from .files import frontmatter, load_json, read_text
from .models import Capability, Inventory
from .pi_resources import (
    RESOURCE_TYPES,
    expand_paths,
    find_agents_skills,
    find_extensions,
    find_markdown,
    find_skills,
    is_enabled,
    override_entries,
    package_location,
    package_resources,
    plain_entries,
    resolve_path,
    string_list,
)

RESOURCE_KINDS = {"extensions": "extension", "skills": "skill", "prompts": "prompt"}
MCP_EXTENSION = "builtin:mcp"
_AUTO_FINDERS = {"extensions": find_extensions, "skills": find_skills, "prompts": find_markdown}
# pi loads the first match in each directory.
CONTEXT_FILES = ("AGENTS.override.md", "AGENTS.md", "AGENTS.MD", "CLAUDE.md", "CLAUDE.MD")
_SYSTEM_PROMPT_FILES = ("SYSTEM.md", "APPEND_SYSTEM.md")
_UNMEASURABLE = (
    ("pi_system_prompt", "built by pi at session start"),
    ("tool_definitions", "extensions and MCP servers register tools at runtime"),
    ("conversation_history_and_tool_results", "session-scoped and not inventoried"),
)


@dataclass(frozen=True)
class ConfigRoot:
    """A directory holding pi settings and resources: the agent directory or a project's .pi."""

    scope: str
    path: Path
    settings: dict[str, Any]
    mcp: dict[str, Any]

    @classmethod
    def load(cls, scope: str, path: Path) -> ConfigRoot:
        return cls(scope, path, load_json(path / "settings.json") or {}, load_json(path / "mcp.json") or {})


def agent_dir(home: Path) -> Path:
    configured = os.environ.get("PI_CODING_AGENT_DIR")
    return resolve_path(configured, Path.cwd(), home) if configured else home / ".pi" / "agent"


def discover_pi(home: Path | None = None, cwd: Path | None = None) -> Inventory:
    home = home or Path.home()
    cwd = cwd or Path.cwd()
    user = ConfigRoot.load("user", agent_dir(home))
    project = ConfigRoot.load("project", cwd / ".pi")
    capabilities = [
        *_configured_resources(project, home),
        *_project_agents_skills(project, home, cwd),
        *user_resources(user, home),
        *_packages(user, project, home),
        *mcp_servers(user, project),
        *_instructions(user, project, cwd),
    ]
    return Inventory(
        capabilities=_without_duplicate_files(capabilities),
        unmeasurable=[{"component": component, "reason": reason} for component, reason in _UNMEASURABLE],
        root=str(cwd),
    )


def _configured_resources(root: ConfigRoot, home: Path) -> Iterator[Capability]:
    """Yield resources from the root's own directories and its settings paths."""
    for resource_type in RESOURCE_TYPES:
        entries = string_list(root.settings.get(resource_type))
        listed = [resolve_path(entry, root.path, home) for entry in plain_entries(entries)]
        paths = _AUTO_FINDERS[resource_type](root.path / resource_type) + expand_paths(listed, resource_type)
        overrides = override_entries(entries)
        enabled = [path for path in paths if is_enabled(path, overrides, root.path)]
        yield from _resources(enabled, resource_type, root.scope, source=str(root.path))


def user_resources(user: ConfigRoot, home: Path) -> Iterator[Capability]:
    """Yield the user's own resources, without packages."""
    yield from _configured_resources(user, home)
    yield from _agents_skills(user, home / ".agents" / "skills")


def _project_agents_skills(project: ConfigRoot, home: Path, cwd: Path) -> Iterator[Capability]:
    for directory in _repository_directories(cwd):
        if directory != home:
            yield from _agents_skills(project, directory / ".agents" / "skills")


def _agents_skills(root: ConfigRoot, directory: Path) -> Iterator[Capability]:
    """Yield skills from a shared `.agents/skills` directory, filtered by the root's settings."""
    overrides = override_entries(string_list(root.settings.get("skills")))
    enabled = [path for path in find_agents_skills(directory) if is_enabled(path, overrides, directory.parent)]
    yield from _resources(enabled, "skills", root.scope, source=str(directory))


def _repository_directories(cwd: Path) -> Iterator[Path]:
    """Yield cwd and its parents up to the repository root, or all parents outside a repository."""
    directories = [cwd, *cwd.parents]
    repository = next((path for path in directories if (path / ".git").exists()), None)
    for directory in directories:
        yield directory
        if directory == repository:
            return


def _packages(user: ConfigRoot, project: ConfigRoot, home: Path) -> Iterator[Capability]:
    """Yield every package's capabilities. A project entry replaces the user's."""
    packages: dict[str, list[Capability]] = {}
    for root in (user, project):
        for entry in package_entries(root.settings):
            capabilities = list(package_capabilities(root, entry, home))
            if capabilities:
                path = Path(capabilities[0].path or "")
                identity = str(path.relative_to(root.path)) if path.is_relative_to(root.path) else str(path)
                packages[identity] = capabilities
    return chain.from_iterable(packages.values())


def package_entries(settings: dict[str, Any]) -> list[Any]:
    entries = settings.get("packages")
    return entries if isinstance(entries, list) else []


def package_capabilities(root: ConfigRoot, entry: Any, home: Path) -> Iterator[Capability]:
    """Yield the package that a settings entry declares, followed by its enabled resources."""
    filters = entry if isinstance(entry, dict) else None
    source = entry.get("source") if isinstance(entry, dict) else entry
    # `autoload: false` only adjusts another entry, so it declares no package of its own.
    if not isinstance(source, str) or (filters or {}).get("autoload") is False:
        return
    name, path = package_location(source, root.path, home)
    yield Capability(
        kind="package",
        name=name,
        scope=root.scope,
        path=str(path),
        source=source,
        details={"installed": path.exists()},
    )
    details = {"package": name, "package_scope": root.scope}
    for resource_type in RESOURCE_TYPES:
        yield from _resources(package_resources(path, resource_type, filters), resource_type, "package", source, details)


def _resources(
    paths: Iterable[Path],
    resource_type: str,
    scope: str,
    source: str,
    details: dict[str, Any] | None = None,
) -> Iterator[Capability]:
    details = details or {}
    for path in paths:
        text, size = read_text(path) if path.is_file() else ("", None)
        metadata = frontmatter(text)
        is_skill = resource_type == "skills"
        # pi does not load skills without a description.
        if is_skill and not re.search(r"^description:", metadata, re.MULTILINE):
            continue
        yield Capability(
            kind=RESOURCE_KINDS[resource_type],
            name=_resource_name(path, details.get("package")),
            scope=scope,
            path=str(path),
            source=source,
            disk_bytes=size,
            metadata_chars=_prompt_chars(metadata) if is_skill else None,
            details=dict(details),
        )


def _resource_name(path: Path, package: str | None) -> str:
    if path.name == "SKILL.md":
        return path.parent.name
    if path.stem == "index":
        # A package's index often sits in a build folder such as dist, which says nothing.
        return package or path.parent.name
    return path.stem


def _prompt_chars(metadata: str) -> int:
    """Estimate a skill's share of the system prompt. Command-only skills are left out of it."""
    is_command_only = re.search(r"^disable-model-invocation:\s*true\b", metadata, re.MULTILINE)
    return 0 if is_command_only else len(metadata)


def mcp_servers(*roots: ConfigRoot) -> Iterator[Capability]:
    """Yield enabled servers. A later root overrides an earlier root's server of the same name."""
    if not _is_mcp_supported(roots):
        return
    servers: dict[str, tuple[ConfigRoot, dict[str, Any]]] = {}
    for root in roots:
        declared = root.mcp.get("mcpServers")
        for name, config in declared.items() if isinstance(declared, dict) else ():
            if not isinstance(config, dict):
                continue
            is_partial = name in servers and not {"command", "url", "type"} & config.keys()
            if is_partial:
                owner, inherited = servers[name]
                servers[name] = (owner, {**inherited, **config})
            else:
                servers[name] = (root, config)
    for name, (root, config) in sorted(servers.items()):
        if config.get("enabled") is not False:
            path = str(root.path / "mcp.json")
            yield Capability(kind="mcp_server", name=name, scope=root.scope, path=path, source="mcp_config")


def _is_mcp_supported(roots: Iterable[ConfigRoot]) -> bool:
    """Tell whether pi's built-in MCP extension is on. The last root that mentions it decides."""
    is_supported = True
    for root in roots:
        entries = string_list(root.settings.get("extensions"))
        if f"-{MCP_EXTENSION}" in entries:
            is_supported = False
        elif f"+{MCP_EXTENSION}" in entries:
            is_supported = True
    return is_supported


def _instructions(user: ConfigRoot, project: ConfigRoot, cwd: Path) -> Iterator[Capability]:
    """Yield context files from the agent directory, cwd and every parent, then system prompt files."""
    locations = [(user.scope, user.path), *((project.scope, path) for path in (cwd, *cwd.parents))]
    for scope, directory in locations:
        path = _first_file(directory / name for name in CONTEXT_FILES)
        if path:
            yield _instruction(path, scope)
    for name in _SYSTEM_PROMPT_FILES:
        path = _first_file(root.path / name for root in (project, user))
        if path:
            yield _instruction(path, project.scope if path.parent == project.path else user.scope)


def _first_file(paths: Iterable[Path]) -> Path | None:
    return next((path for path in paths if path.is_file()), None)


def _instruction(path: Path, scope: str) -> Capability:
    return Capability(
        kind="instruction",
        name=path.name,
        scope=scope,
        path=str(path),
        source="pi_instructions",
        disk_bytes=path.stat().st_size,
    )


def _without_duplicate_files(capabilities: list[Capability]) -> list[Capability]:
    """Keep the first of any resources that are the same file. Servers share one file, so skip them."""
    seen: set[tuple[str, str]] = set()
    unique: list[Capability] = []
    for capability in capabilities:
        key = (capability.kind, os.path.realpath(capability.path or ""))
        if capability.kind != "mcp_server" and key in seen:
            continue
        seen.add(key)
        unique.append(capability)
    return unique
