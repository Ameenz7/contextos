from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def user_config_dir(home: Path | None = None) -> Path:
    home = home or Path.home()
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "contextos"
    return home / ".config" / "contextos"


def project_config_dir(cwd: Path | None = None) -> Path:
    cwd = cwd or Path.cwd()
    return cwd / ".contextos"


def _read_config(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"could not read config {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"config {path} must contain a JSON object")
    return data


def load_config(home: Path | None = None, cwd: Path | None = None) -> dict[str, Any]:
    home = home or Path.home()
    cwd = cwd or Path.cwd()
    config: dict[str, Any] = {}
    for path in (
        user_config_dir(home) / "config.json",
        project_config_dir(cwd) / "config.json",
    ):
        if path.is_file():
            config.update(_read_config(path))
    return config


def write_project_config(cwd: Path | None = None, force: bool = False) -> Path:
    directory = project_config_dir(cwd)
    path = directory / "config.json"
    if path.exists() and not force:
        raise FileExistsError(f"config already exists: {path}")
    directory.mkdir(parents=True, exist_ok=True)
    data = {
        "version": 1,
        "launcher": {
            "command": "claude",
        },
    }
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path
