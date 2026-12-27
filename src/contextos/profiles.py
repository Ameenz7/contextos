from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from .config import user_config_dir
from .favorites import FAVORITES_SELECTOR, expand_favorites, load_favorites
from .models import Capability, Inventory


@dataclass
class Profile:
    name: str
    description: str = ""
    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


BUILTIN_PROFILES = {
    "full": Profile(
        name="full",
        description="All discovered capabilities.",
        include=["*"],
    ),
    "minimal": Profile(
        name="minimal",
        description="Project instructions and reusable knowledge only.",
        include=["instruction:*", "knowledge:*"],
    ),
    "instructions-only": Profile(
        name="instructions-only",
        description="Project instructions only.",
        include=["instruction:*"],
    ),
    "favorites": Profile(
        name="favorites",
        description="Project instructions, knowledge and your favorites.",
        include=["instruction:*", "knowledge:*", FAVORITES_SELECTOR],
    ),
}


def _profile_from_dict(data: Any, default_name: str) -> Profile:
    if not isinstance(data, dict):
        raise ValueError("profile must be a JSON object")
    name = str(data.get("name") or default_name)
    description = str(data.get("description") or "")
    include = data.get("include", [])
    exclude = data.get("exclude", [])
    if not isinstance(include, list) or not all(isinstance(item, str) for item in include):
        raise ValueError(f"profile {name!r} include must be a list of strings")
    if not isinstance(exclude, list) or not all(isinstance(item, str) for item in exclude):
        raise ValueError(f"profile {name!r} exclude must be a list of strings")
    return Profile(name=name, description=description, include=include, exclude=exclude)


def load_profiles(home: Path | None = None, cwd: Path | None = None) -> dict[str, Profile]:
    home = home or Path.home()
    cwd = cwd or Path.cwd()
    profiles = {
        name: Profile(
            name=profile.name,
            description=profile.description,
            include=list(profile.include),
            exclude=list(profile.exclude),
        )
        for name, profile in BUILTIN_PROFILES.items()
    }
    directories = (
        user_config_dir(home) / "profiles",
        cwd / ".contextos" / "profiles",
    )
    for directory in directories:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(f"could not read profile {path}: {exc}") from exc
            profile = _profile_from_dict(data, path.stem)
            profiles[profile.name] = profile
    if any(FAVORITES_SELECTOR in profile.include + profile.exclude for profile in profiles.values()):
        favorites = load_favorites(home)
        for profile in profiles.values():
            profile.include = expand_favorites(profile.include, favorites)
            profile.exclude = expand_favorites(profile.exclude, favorites)
    return profiles


def get_profile(name: str, profiles: dict[str, Profile]) -> Profile:
    if name not in profiles:
        available = ", ".join(sorted(profiles))
        raise ValueError(f"unknown profile {name!r}; available: {available}")
    return profiles[name]


def matches_selector(capability: Capability, selector: str) -> bool:
    if selector == "*":
        return True
    kind, separator, pattern = selector.partition(":")
    if not separator or not kind or not pattern:
        return False
    return capability.kind == kind and fnmatchcase(capability.name, pattern)


def mentions_kind(profile: Profile, kind: str) -> bool:
    """Tell whether a profile can select anything of this kind, installed or not."""
    return any(selector == "*" or selector.startswith(f"{kind}:") for selector in profile.include)


def select_capabilities(inventory: Inventory, profile: Profile) -> list[Capability]:
    included = [
        capability
        for capability in inventory.capabilities
        if any(matches_selector(capability, selector) for selector in profile.include)
    ]
    # Selecting a pi package selects the resources it provides.
    packages = {capability.name for capability in included if capability.kind == "package"}
    selected = [
        capability
        for capability in inventory.capabilities
        if capability in included or capability.details.get("package") in packages
    ]
    excluded = {
        id(capability)
        for capability in selected
        if any(matches_selector(capability, selector) for selector in profile.exclude)
    }
    return [capability for capability in selected if id(capability) not in excluded]
