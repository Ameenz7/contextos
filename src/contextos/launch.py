from __future__ import annotations

import json
import os
import shlex
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .measure import measure_inventory
from .models import Inventory
from .profiles import Profile, select_capabilities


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


def materialize_launch_plan(
    plan: dict[str, Any],
    run_dir: Path,
) -> tuple[Path, list[str], dict[str, str]]:
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest = run_dir / "manifest.json"
    manifest.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    profile_name = plan["profile"]["name"]
    values = {
        "profile": profile_name,
        "manifest": str(manifest),
        "run_dir": str(run_dir),
    }
    try:
        rendered = plan["command"].format(**values)
    except KeyError as exc:
        raise ValueError(f"unknown command placeholder: {exc}") from exc
    argv = shlex.split(rendered)
    if not argv:
        raise ValueError("launch command is empty")
    env = os.environ.copy()
    env.update(
        {
            "CONTEXTOS_PROFILE": profile_name,
            "CONTEXTOS_MANIFEST": str(manifest),
            "CONTEXTOS_RUN_DIR": str(run_dir),
        }
    )
    return manifest, argv, env


def execute_launch_plan(argv: list[str], env: dict[str, str]) -> int:
    return subprocess.run(argv, env=env, check=False).returncode
