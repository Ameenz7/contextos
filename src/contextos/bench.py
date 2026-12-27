"""Benchmark profiles with Claude Code's own /context report."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

# Rows in /context that describe remaining room, not loaded context.
_NON_USAGE_CATEGORIES = {"Free space", "Autocompact buffer"}
_TOKENS_LINE = re.compile(r"\*\*Tokens:\*\*\s*([0-9.]+[km]?)\s*/\s*([0-9.]+[km]?)", re.IGNORECASE)
_TABLE_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*~?([0-9.]+[km]?)\s*\|")


def parse_token_count(value: str) -> int:
    value = value.strip().lower().lstrip("~")
    multiplier = 1
    if value.endswith("k"):
        multiplier, value = 1_000, value[:-1]
    elif value.endswith("m"):
        multiplier, value = 1_000_000, value[:-1]
    return round(float(value) * multiplier)


def parse_context_report(text: str) -> dict[str, Any]:
    """Parse the markdown printed by `claude -p /context`."""
    total_match = _TOKENS_LINE.search(text)
    if total_match is None:
        raise ValueError("could not find the token total in /context output")
    categories: dict[str, int] = {}
    in_categories = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("###"):
            in_categories = "usage by category" in stripped.lower()
            continue
        if not in_categories:
            continue
        match = _TABLE_ROW.match(stripped)
        if match and match.group(1) not in {"Category"}:
            categories[match.group(1)] = parse_token_count(match.group(2))
    if not categories:
        raise ValueError("could not find the category table in /context output")
    return {
        "total_tokens": parse_token_count(total_match.group(1)),
        "context_window": parse_token_count(total_match.group(2)),
        "categories": categories,
    }


def run_context_probe(argv: list[str], env: dict[str, str], timeout: float = 120) -> dict[str, Any]:
    """Start Claude Code with the launch arguments and capture /context."""
    probe_argv = [*argv, "-p", "/context"]
    try:
        result = subprocess.run(
            probe_argv,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"/context probe failed: {exc}") from exc
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise ValueError(f"/context probe exited with {result.returncode}: {detail}")
    report = parse_context_report(result.stdout)
    report["argv"] = probe_argv
    return report


def loaded_tokens(report: dict[str, Any]) -> int:
    """Everything the session loaded, including deferred rows the total leaves out."""
    return sum(value for name, value in report["categories"].items() if name not in _NON_USAGE_CATEGORIES)


def probe_repeatedly(
    argv: list[str],
    env: dict[str, str],
    runs: int = 3,
    timeout: float = 120,
    probe: Callable[..., dict[str, Any]] = run_context_probe,
) -> dict[str, Any]:
    """Probe several times and keep the run with the most context loaded.

    claude.ai connectors and some MCP servers connect in the background, so a
    single probe can run before they finish and under-report.
    """
    if runs < 1:
        raise ValueError("runs must be at least 1")
    reports = [probe(argv, env, timeout=timeout) for _ in range(runs)]
    loaded = [loaded_tokens(report) for report in reports]
    chosen = dict(reports[loaded.index(max(loaded))])
    chosen["runs"] = [
        {"total_tokens": report["total_tokens"], "loaded_tokens": value}
        for report, value in zip(reports, loaded)
    ]
    chosen["variation_percent"] = round(100 * (max(loaded) - min(loaded)) / max(loaded), 1) if max(loaded) else 0.0
    return chosen


def record_benchmark(manifest: Path, report: dict[str, Any]) -> None:
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["benchmark"] = report
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def compare_reports(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    names = [
        name
        for name in dict.fromkeys([*baseline["categories"], *candidate["categories"]])
        if name not in _NON_USAGE_CATEGORIES
    ]
    rows = []
    for name in names:
        before = baseline["categories"].get(name, 0)
        after = candidate["categories"].get(name, 0)
        rows.append({"category": name, "baseline": before, "profile": after, "delta": after - before})
    before_total = baseline["total_tokens"]
    after_total = candidate["total_tokens"]
    saved = before_total - after_total
    return {
        "rows": rows,
        "baseline_total": before_total,
        "profile_total": after_total,
        "tokens_saved": saved,
        "percent_saved": round(100 * saved / before_total, 1) if before_total else 0.0,
    }
