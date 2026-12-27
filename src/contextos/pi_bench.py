"""Measure what pi puts in its first request, without sending the request."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .files import load_json

_PROBE = Path(__file__).with_name("pi_probe.js")
_CHARS_PER_TOKEN = 4  # pi's own estimate
_SECTION_CATEGORIES = {
    "project_context": "Instructions",
    "skills": "Skills",
    "mcp_servers": "MCP servers",
}
_SECTION = re.compile(rf"^<({'|'.join(_SECTION_CATEGORIES)})>$.*?^</\1>$", re.DOTALL | re.MULTILINE)


def run_pi_probe(argv: list[str], env: dict[str, str], timeout: float = 120) -> dict[str, Any]:
    """Start pi with the launch arguments and report the size of its first request."""
    probe_argv = [*argv, "--no-session", "--extension", str(_PROBE), "--print", "hi"]
    with tempfile.TemporaryDirectory(prefix="contextos-") as directory:
        output = Path(directory) / "request.json"
        try:
            result = subprocess.run(
                probe_argv,
                env={**env, "CONTEXTOS_PROBE_OUTPUT": str(output)},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError(f"pi probe failed: {exc}") from exc
        record = load_json(output)
    if record is None:
        detail = result.stderr.strip() or result.stdout.strip() or "pi stopped before building a request"
        raise ValueError(f"pi probe exited with {result.returncode}: {detail}")
    return {**summarize_request(record), "argv": probe_argv}


def summarize_request(record: dict[str, Any]) -> dict[str, Any]:
    """Estimate tokens per category, in the shape that `compare_reports` expects."""
    tools = record["tools"]
    if tools is None:
        if record["activeTools"]:
            raise ValueError(f"could not find the tool definitions in pi's request to {record.get('model')}")
        tools = []
    deferred = [tool for tool in tools if tool.get("defer_loading")]
    loaded = [tool for tool in tools if not tool.get("defer_loading")]
    start = {**_prompt_categories(record["prompt"]), "Tools": _estimate_tokens(_to_json(loaded)) if loaded else 0}
    categories = dict(start)
    if deferred:
        categories["Tools (deferred)"] = _estimate_tokens(_to_json(deferred))
    return {
        "total_tokens": sum(start.values()),
        "context_window": record.get("contextWindow"),
        "model": record.get("model"),
        "estimated": True,
        "categories": categories,
    }


def _prompt_categories(prompt: str) -> dict[str, int]:
    sections = {_SECTION_CATEGORIES[match[1]]: match[0] for match in _SECTION.finditer(prompt)}
    remainder = _SECTION.sub("", prompt)
    return {name: _estimate_tokens(text) for name, text in {"System prompt": remainder, **sections}.items()}


def _to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _estimate_tokens(text: str) -> int:
    return -(-len(text) // _CHARS_PER_TOKEN)
