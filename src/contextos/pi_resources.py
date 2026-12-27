"""Find the resource files pi loads, following the rules of pi's package manager.

Known gaps: ignore files (.gitignore and similar) and brace globs are not applied,
and `*` in a filter also matches across directories.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from .files import load_json

RESOURCE_TYPES = ("extensions", "skills", "prompts")

_OVERRIDE_PREFIXES = ("!", "+", "-")
_EXTENSION_SUFFIXES = (".ts", ".js")


def string_list(value: Any) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def resolve_path(value: str, base: Path, home: Path) -> Path:
    if value == "~" or value.startswith("~/"):
        return home / value[2:]
    return base / value


def plain_entries(entries: Iterable[str]) -> list[str]:
    return [entry for entry in entries if not entry.startswith(_OVERRIDE_PREFIXES)]


def override_entries(entries: Iterable[str]) -> list[str]:
    return [entry for entry in entries if entry.startswith(_OVERRIDE_PREFIXES)]


def is_enabled(path: Path, patterns: list[str], base: Path) -> bool:
    """Apply pi's filters: globs include, `!` excludes, `+` and `-` force one exact path."""
    names = _matchable_names(path, base)

    def matches(prefix: str) -> bool:
        globs = [pattern[1:] for pattern in patterns if pattern.startswith(prefix)]
        return any(fnmatchcase(name, glob) for name in names for glob in globs)

    def is_listed(prefix: str) -> bool:
        exact = {pattern[1:].removeprefix("./") for pattern in patterns if pattern.startswith(prefix)}
        return not exact.isdisjoint(names)

    if is_listed("-"):
        return False
    if is_listed("+"):
        return True
    if matches("!"):
        return False
    includes = plain_entries(patterns)
    return not includes or any(fnmatchcase(name, glob) for name in names for glob in includes)


def _matchable_names(path: Path, base: Path) -> set[str]:
    # A skill can be named by its SKILL.md or by its directory.
    candidates = [path, path.parent] if path.name == "SKILL.md" else [path]
    names: set[str] = set()
    for candidate in candidates:
        names.update((candidate.name, candidate.as_posix()))
        if candidate.is_relative_to(base):
            names.add(candidate.relative_to(base).as_posix())
    return names


def _visible_children(directory: Path) -> list[Path]:
    try:
        children = sorted(directory.iterdir())
    except OSError:
        return []
    return [child for child in children if not child.name.startswith(".") and child.name != "node_modules"]


def _walk_directories(root: Path) -> Iterator[Path]:
    """Yield root and its visible subdirectories, stopping below any skill directory."""
    pending, seen = [root], set()
    while pending:
        directory = pending.pop(0)
        real_path = os.path.realpath(directory)
        if real_path in seen or not directory.is_dir():
            continue
        seen.add(real_path)
        yield directory
        if not (directory / "SKILL.md").is_file():
            pending += [child for child in _visible_children(directory) if child.is_dir()]


def find_skills(root: Path) -> list[Path]:
    """Find SKILL.md directories at any depth, plus standalone Markdown skills in root."""
    directories = list(_walk_directories(root))
    skills = [directory / "SKILL.md" for directory in directories if (directory / "SKILL.md").is_file()]
    if root / "SKILL.md" in skills:
        return skills
    return skills + find_markdown(root)


def find_agents_skills(root: Path) -> list[Path]:
    """Like find_skills, but `.agents/skills` allows standalone skills only in subdirectories."""
    skills: list[Path] = []
    for directory in _walk_directories(root):
        skill = directory / "SKILL.md"
        if skill.is_file():
            skills.append(skill)
        elif directory != root:
            skills += find_markdown(directory)
    return skills


def find_markdown(directory: Path) -> list[Path]:
    return [path for path in _visible_children(directory) if path.suffix == ".md" and path.is_file()]


def _find_markdown_recursive(root: Path) -> list[Path]:
    return [path for directory in _walk_directories(root) for path in find_markdown(directory)]


def find_extensions(root: Path) -> list[Path]:
    entry_points = _extension_entry_points(root)
    if entry_points:
        return entry_points
    found: list[Path] = []
    for child in _visible_children(root):
        if child.is_dir():
            found += _extension_entry_points(child)
        elif child.suffix in _EXTENSION_SUFFIXES:
            found.append(child)
    return found


def _extension_entry_points(directory: Path) -> list[Path]:
    declared = [directory / entry for entry in string_list(_pi_manifest(directory).get("extensions"))]
    existing = [path for path in declared if path.exists()]
    if existing:
        return existing
    indexes = (directory / f"index{suffix}" for suffix in _EXTENSION_SUFFIXES)
    return [path for path in indexes if path.is_file()][:1]


_FINDERS = {
    "extensions": find_extensions,
    "skills": find_skills,
    "prompts": _find_markdown_recursive,
}


def expand_paths(paths: Iterable[Path], resource_type: str) -> list[Path]:
    """Turn a mix of files and directories into resource files."""
    files: list[Path] = []
    for path in paths:
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            files += _FINDERS[resource_type](path)
    return files


def _pi_manifest(directory: Path) -> dict[str, Any]:
    manifest = (load_json(directory / "package.json") or {}).get("pi")
    return manifest if isinstance(manifest, dict) else {}


def package_resources(root: Path, resource_type: str, filters: dict[str, Any] | None) -> list[Path]:
    """List a package's resources that its manifest exposes and the user's filters keep.

    `filters` is the object form of a settings entry, or None for a plain source string.
    """
    if filters is not None and filters.get(resource_type) == []:
        return []
    manifest = _pi_manifest(root)
    is_listed = resource_type in manifest
    lists_others = any(name in manifest for name in (*RESOURCE_TYPES, "themes"))
    if is_listed:
        entries = string_list(manifest[resource_type])
    elif lists_others and filters is None:
        # With the object form, pi falls back to the conventional directory instead.
        entries = []
    else:
        entries = [resource_type]
    paths = [path for entry in plain_entries(entries) for path in _expand_entry(root, entry)]
    exposed_by = override_entries(entries)
    kept_by = string_list((filters or {}).get(resource_type))
    return [
        path
        for path in expand_paths(paths, resource_type)
        if is_enabled(path, exposed_by, root) and is_enabled(path, kept_by, root)
    ]


def _expand_entry(root: Path, entry: str) -> list[Path]:
    relative = entry.removeprefix("./")
    return sorted(root.glob(relative)) if re.search(r"[*?\[]", relative) else [root / relative]


def package_location(source: str, base: Path, home: Path) -> tuple[str, Path]:
    """Return a package's name and install path for a source declared in base/settings.json."""
    if source.startswith("npm:"):
        name = re.sub(r"(?<=.)@.*$", "", source.removeprefix("npm:"))
        return name, base / "npm" / "node_modules" / name
    if source.startswith("git:") or "://" in source:
        repository = _git_repository(source)
        return repository.rsplit("/", 1)[-1], base / "git" / repository
    path = resolve_path(source, base, home).resolve()
    return path.name, path


def _git_repository(source: str) -> str:
    """Reduce any git URL form to host/owner/name, without its ref."""
    location = re.sub(r"^\w+://", "", source.removeprefix("git:"))
    location = re.sub(r"^[^/@]+@", "", location)
    location = location.split("@", 1)[0].split("#", 1)[0]
    location = re.sub(r"^([^/:]+):(?!\d+/)", r"\1/", location)
    return location.rstrip("/").removesuffix(".git")
