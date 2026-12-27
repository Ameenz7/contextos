from __future__ import annotations

import argparse
import json
import shlex
import shutil
import sys
from pathlib import Path

from . import __version__
from .apply import SCOPES, apply_profile, available_items, read_state, reset_profile
from .bench import compare_reports, probe_repeatedly, record_benchmark, run_context_probe
from .config import load_config, project_config_dir, user_config_dir, write_project_config
from .discovery import discover
from .favorites import favorites_path, load_favorites, save_favorites, validate_selector
from .launch import (
    build_launch_plan,
    default_run_dir,
    execute_launch_plan,
    materialize_launch_plan,
)
from .measure import measure_inventory
from .pi_apply import apply_pi_profile, read_pi_state, reset_pi_profile
from .pi_bench import run_pi_probe
from .pi_discovery import discover_pi
from .pi_launch import materialize_pi_launch
from .profiles import get_profile, load_profiles, mentions_kind, select_capabilities
from .session import main as session_main


_DISCOVERERS = {"claude": discover, "pi": discover_pi}
_PROBES = {"claude": run_context_probe, "pi": run_pi_probe}


def _print_inventory(inventory) -> None:
    print(f"Inventory root: {inventory.root}")
    if not inventory.capabilities:
        print("No capabilities discovered.")
    for capability in inventory.capabilities:
        location = capability.path or ""
        print(f"{capability.kind:12} {capability.scope:8} {capability.name} {location}".rstrip())
    for item in inventory.unmeasurable:
        print(f"unmeasurable: {item['component']} ({item['reason']})")


def _cmd_init(args) -> int:
    cwd = Path.cwd()
    config_path = write_project_config(cwd, force=args.force)
    profiles_dir = cwd / ".contextos" / "profiles"
    profiles_dir.mkdir(parents=True, exist_ok=True)
    profile_path = profiles_dir / "minimal.json"
    if not profile_path.exists() or args.force:
        profile_path.write_text(
            json.dumps(
                {
                    "name": "minimal",
                    "description": "Project instructions and reusable knowledge only.",
                    "include": ["instruction:*", "knowledge:*"],
                    "exclude": [],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    print(f"Wrote {config_path}")
    print(f"Wrote {profile_path}")
    return 0


def _cmd_inventory(args) -> int:
    inventory = _DISCOVERERS[args.target]()
    if args.json:
        print(json.dumps(inventory.to_dict(), indent=2))
    else:
        _print_inventory(inventory)
    return 0


def _cmd_profiles(_args) -> int:
    profiles = load_profiles()
    for name in sorted(profiles):
        profile = profiles[name]
        print(f"{name:20} {profile.description}")
    return 0


def _cmd_session(_args) -> int:
    return session_main()


def _cmd_measure(args) -> int:
    inventory = _DISCOVERERS[args.target]()
    selected = None
    if args.profile:
        profiles = load_profiles()
        profile = get_profile(args.profile, profiles)
        selected = select_capabilities(inventory, profile)
    result = measure_inventory(inventory, selected)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        measured = result["measured"]
        estimates = result["estimates"]
        print("Measured:")
        print(f"  total disk bytes: {measured['total_disk_bytes']}")
        for kind, count in sorted(measured["counts"].items()):
            print(f"  {kind}: {count}")
        print("Estimates:")
        for key, value in sorted(estimates.items()):
            print(f"  {key}: {value}")
        for item in result["unmeasurable"]:
            print(f"unmeasurable: {item['component']} ({item['reason']})")
    return 0


def _cmd_launch(args) -> int:
    inventory = _DISCOVERERS[args.target]()
    profiles = load_profiles()
    profile = get_profile(args.profile, profiles)
    plan = build_launch_plan(profile, inventory, _launcher_command(args))
    run_dir = Path(args.run_dir) if args.run_dir else default_run_dir(profile.name)
    manifest, argv, env = _materialize(args.target, plan, inventory, run_dir, require_enforcement=args.execute)
    if args.json:
        print(
            json.dumps(
                {
                    "manifest": str(manifest),
                    "argv": argv,
                    "environment": {
                        key: env[key]
                        for key in sorted(env)
                        if key.startswith("CONTEXTOS_")
                    },
                },
                indent=2,
            )
        )
    else:
        print(f"Wrote launch manifest: {manifest}")
        print(f"Command: {shlex.join(argv)}")
        print(
            "Environment: "
            f"CONTEXTOS_PROFILE={env['CONTEXTOS_PROFILE']} "
            f"CONTEXTOS_MANIFEST={env['CONTEXTOS_MANIFEST']} "
            f"CONTEXTOS_RUN_DIR={env['CONTEXTOS_RUN_DIR']}"
        )
    if args.execute:
        return execute_launch_plan(argv, env)
    return 0


def _materialize(target, plan, inventory, run_dir, require_enforcement):
    if target == "pi":
        return materialize_pi_launch(plan, inventory, run_dir)
    return materialize_launch_plan(plan, run_dir, require_enforcement=require_enforcement)


def _launcher_command(args) -> str:
    if args.target == "pi":
        # The configured launcher is for Claude Code.
        return args.command or "pi"
    launcher = load_config().get("launcher", {})
    default_command = launcher.get("command", "claude") if isinstance(launcher, dict) else "claude"
    return args.command or default_command


_VARIATION_WARNING_PERCENT = 5.0


def _benchmark_profile(name, inventory, profiles, command, args):
    profile = get_profile(name, profiles)
    plan = build_launch_plan(profile, inventory, command)
    run_dir = default_run_dir(profile.name)
    manifest, argv, env = _materialize(args.target, plan, inventory, run_dir, require_enforcement=True)
    report = probe_repeatedly(argv, env, runs=args.runs, timeout=args.timeout, probe=_PROBES[args.target])
    if report["variation_percent"] > _VARIATION_WARNING_PERCENT:
        loaded = [run["loaded_tokens"] for run in report["runs"]]
        print(
            f"warning: {name} varied {report['variation_percent']}% across {len(loaded)} runs "
            f"({min(loaded):,}-{max(loaded):,} tokens loaded); using the run with the most context. "
            "Connectors load in the background; try a higher --runs if results still differ.",
            file=sys.stderr,
        )
    record_benchmark(manifest, report)
    return manifest, report


def _cmd_bench(args) -> int:
    inventory = _DISCOVERERS[args.target]()
    profiles = load_profiles()
    command = _launcher_command(args)
    baseline_manifest, baseline = _benchmark_profile(args.baseline, inventory, profiles, command, args)
    profile_manifest, candidate = _benchmark_profile(args.profile, inventory, profiles, command, args)
    comparison = compare_reports(baseline, candidate)
    if args.json:
        print(
            json.dumps(
                {
                    "baseline": {"profile": args.baseline, "manifest": str(baseline_manifest), **baseline},
                    "profile": {"profile": args.profile, "manifest": str(profile_manifest), **candidate},
                    "comparison": comparison,
                },
                indent=2,
            )
        )
        return 0
    width = max([len("Category"), *(len(row["category"]) for row in comparison["rows"])])
    print(f"{'Category':{width}}  {args.baseline:>10}  {args.profile:>10}  {'delta':>8}")
    for row in comparison["rows"]:
        print(f"{row['category']:{width}}  {row['baseline']:>10,}  {row['profile']:>10,}  {row['delta']:>+8,}")
    print(
        f"{'Total':{width}}  {comparison['baseline_total']:>10,}  "
        f"{comparison['profile_total']:>10,}  {-comparison['tokens_saved']:>+8,}"
    )
    print(
        f"{args.profile} saves {comparison['tokens_saved']:,} tokens "
        f"({comparison['percent_saved']}%) at session start compared with {args.baseline}."
    )
    if any("(deferred)" in row["category"] for row in comparison["rows"]):
        print("Deferred rows load only on demand and are not part of the total.")
    if candidate.get("estimated"):
        print("Token counts are estimates (4 characters per token). No request was sent.")
    print(f"Manifests: {baseline_manifest} {profile_manifest}")
    return 0


def _describe_changes(changes) -> list[str]:
    lines = []
    plugins = sorted({plugin_id.split("@", 1)[0] for plugin_id in changes.get("enabledPlugins", {})})
    if plugins:
        lines.append(f"plugins off ({len(plugins)}): {', '.join(plugins)}")
    skills = sorted(changes.get("skillOverrides", {}))
    if skills:
        lines.append(f"skills off ({len(skills)}): {', '.join(skills)}")
    servers = sorted(entry["serverName"] for entry in changes.get("deniedMcpServers", []))
    if servers:
        lines.append(f"MCP servers off ({len(servers)}): {', '.join(servers)}")
    tools = [rule for rule in changes.get("permissions", {}).get("deny", []) if not rule.startswith("mcp__")]
    if tools:
        lines.append(f"optional built-in tools off ({len(tools)}): {', '.join(tools)}")
    if changes.get("disableClaudeAiConnectors"):
        lines.append("claude.ai connectors off")
    return lines or ["nothing to turn off"]


def _claude_scope(args) -> str:
    return args.scope or "project"


def _reject_project_scope(args) -> None:
    if args.scope == "project":
        raise ValueError("pi profiles apply to every folder; pi's project settings can't turn off your own resources")


def _apply_to_pi(profile, args) -> int:
    _reject_project_scope(args)
    result = apply_pi_profile(profile, dry_run=args.dry_run, measure=not args.no_measure, timeout=args.timeout)
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    if result.get("reset_only"):
        verb = "would be" if args.dry_run else "was"
        print(f"{profile.name} loads everything, so any applied profile {verb} removed from {result['settings_path']}.")
        return 0
    verb = "Would apply" if args.dry_run else "Applied"
    print(f"{verb} profile {profile.name} to {result['settings_path']}")
    print(f"  off ({len(result['off'])}): {', '.join(result['off']) or 'nothing'}")
    if not mentions_kind(profile, "instruction"):
        print("  Instruction files such as AGENTS.md still load; pi has no setting for them.")
    if args.dry_run:
        return 0
    _print_pi_saving(result["before"], result["after"])
    print("Start a new pi session to use it. Undo with: contextos reset --target pi (or /contextos reset inside pi)")
    return 0


def _print_pi_saving(before, after) -> None:
    error = before.get("error") or after.get("error")
    if error:
        print(f"Could not measure the saving: {error}")
    elif before and after:
        start, end = before["session_start_tokens"], after["session_start_tokens"]
        print(f"Session start, estimated: {start:,} -> {end:,} tokens ({start - end:,} saved).")


def _cmd_apply(args) -> int:
    profile = get_profile(args.profile, load_profiles())
    if args.target == "pi":
        return _apply_to_pi(profile, args)
    scope = _claude_scope(args)
    result = apply_profile(
        profile,
        scope=scope,
        dry_run=args.dry_run,
        measure=not args.no_measure,
        timeout=args.timeout,
    )
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    if result.get("reset_only"):
        print(f"{profile.name} loads everything, so any applied profile was removed from {result['settings_path']}.")
        return 0
    verb = "Would apply" if result["dry_run"] else "Applied"
    print(f"{verb} profile {profile.name} to {result['settings_path']}")
    for line in _describe_changes(result["changes"]):
        print(f"  {line}")
    desktop_off = result["desktop_off"]
    if desktop_off:
        names = ", ".join(item["selector"] for item in desktop_off)
        print(f"  Claude Desktop servers and connectors off ({len(desktop_off)}): {names}")
    before = result["before"]
    after = result.get("after")
    if after:
        saved = before["session_start_tokens"] - after["session_start_tokens"]
        print(
            f"Session start, measured in the terminal: {before['session_start_tokens']:,} -> {after['session_start_tokens']:,} tokens "
            f"({saved:,} saved). Everything loaded: {before['loaded_tokens']:,} -> {after['loaded_tokens']:,}."
        )
        if desktop_off:
            print("Claude Desktop loads more than the terminal, so run /context in a new Desktop session for its number.")
    if not result["dry_run"]:
        where = "this folder" if scope == "project" else "every folder"
        print(f"Start a new session (terminal or Claude Desktop) in {where} to use it. Undo with: contextos reset" + (" --scope user" if scope == "user" else ""))
    return 0


def _print_items(items, favorites) -> None:
    for number, item in enumerate(items, 1):
        mark = "*" if item["selector"] in favorites else " "
        tokens = f"~{item['tokens']:,} tokens" if item["tokens"] else ""
        tools = f"({', '.join(item['tools'])}...)" if item.get("tools") else ""
        print(f"{number:3} {mark} {item['selector']:48} {item['source']:16} {tokens} {tools}".rstrip())


def _pick_favorites(items, favorites) -> list[str]:
    _print_items(items, favorites)
    answer = input("Numbers to keep, separated by spaces (Enter keeps the current * list): ").replace(",", " ").split()
    if not answer:
        return favorites
    try:
        numbers = [int(value) for value in answer]
    except ValueError as exc:
        raise ValueError("enter numbers from the list, such as: 1 4 7") from exc
    if any(number < 1 or number > len(items) for number in numbers):
        raise ValueError(f"numbers must be between 1 and {len(items)}")
    # Keep favorites this list cannot show, such as wildcards.
    shown = {item["selector"] for item in items}
    return [item for item in favorites if item not in shown] + [items[number - 1]["selector"] for number in numbers]


def _cmd_favorites(args) -> int:
    favorites = load_favorites()
    if args.action in {"add", "remove", "set"} and not args.selectors:
        raise ValueError(f"favorites {args.action} needs at least one selector, such as plugin:superpowers")
    if args.action not in {"add", "remove", "set"} and args.selectors:
        raise ValueError(f"favorites {args.action} takes no selectors")
    if args.action in {"available", "pick"}:
        items = available_items(timeout=args.timeout)
        if args.action == "available":
            if args.json:
                print(json.dumps([{**item, "favorite": item["selector"] in favorites} for item in items], indent=2))
            else:
                _print_items(items, favorites)
            return 0
        updated = _pick_favorites(items, favorites)
    elif args.action == "add":
        updated = favorites + args.selectors
    elif args.action == "set":
        updated = args.selectors
    elif args.action == "remove":
        removed = {validate_selector(selector) for selector in args.selectors}
        missing = sorted(removed - set(favorites))
        if missing:
            raise ValueError(f"not in favorites: {', '.join(missing)}")
        updated = [selector for selector in favorites if selector not in removed]
    else:
        updated = favorites
    if args.action != "list":
        updated = save_favorites(updated)
    if args.json:
        print(json.dumps({"path": str(favorites_path()), "favorites": updated}, indent=2))
        return 0
    print("Favorites:" if updated else "No favorites yet. Choose some with: contextos favorites pick")
    for selector in updated:
        print(f"  {selector}")
    if args.action != "list":
        print("Run `contextos apply favorites` to use them in new sessions.")
    return 0


def _cmd_reset(args) -> int:
    if args.target == "pi":
        _reject_project_scope(args)
        state, where = reset_pi_profile(), "to pi"
    else:
        scope = _claude_scope(args)
        state, where = reset_profile(scope), f"at {scope} scope"
    if state is None:
        print(f"No profile is applied {where}.")
        return 0
    print(f"Removed profile {state['profile']} from {state['settings_path']}. New sessions load everything again.")
    return 0


def _cmd_status(args) -> int:
    cwd, home = Path.cwd(), Path.home()
    states = {scope: read_state(scope, cwd, home) for scope in SCOPES}
    states["pi"] = read_pi_state(home)
    if args.json:
        print(json.dumps(states, indent=2))
        return 0
    for scope, state in states.items():
        if state is None:
            print(f"{scope}: no profile applied")
        else:
            print(f"{scope}: {state['profile']} (applied {state['applied_at']}, {state['settings_path']})")
    return 0


def _cmd_doctor(args) -> int:
    cwd = Path.cwd()
    home = Path.home()
    claude = shutil.which("claude")
    checks = [
        {
            "name": "python",
            "ok": sys.version_info >= (3, 10),
            "detail": sys.version.split()[0],
        },
        {
            "name": "claude_cli",
            "ok": claude is not None,
            "detail": claude or "not found on PATH",
        },
    ]
    # Configuration is optional: built-in profiles and the default launcher work without it.
    optional = [
        {
            "name": "project_config",
            "ok": (project_config_dir(cwd) / "config.json").is_file(),
            "detail": str(project_config_dir(cwd) / "config.json"),
            "hint": "optional; run `contextos init` to create it",
        },
        {
            "name": "user_config_dir",
            "ok": user_config_dir(home).is_dir(),
            "detail": str(user_config_dir(home)),
            "hint": "optional; holds user profiles",
        },
    ]
    if args.json:
        print(json.dumps({"checks": checks, "optional": optional}, indent=2))
    else:
        for check in checks:
            status = "ok" if check["ok"] else "missing"
            print(f"{check['name']}: {status} ({check['detail']})")
        for check in optional:
            status = "ok" if check["ok"] else f"not set, {check['hint']}"
            print(f"{check['name']}: {status} ({check['detail']})")
    return 0 if all(check["ok"] for check in checks) else 1


def _add_target_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--target",
        choices=tuple(_DISCOVERERS),
        default="claude",
        help="coding agent to use (default: claude)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="contextos", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="create project ContextOS configuration")
    init_parser.add_argument("--force", action="store_true", help="overwrite existing files")
    init_parser.set_defaults(func=_cmd_init)

    inventory_parser = subparsers.add_parser("inventory", help="discover installed capabilities")
    _add_target_argument(inventory_parser)
    inventory_parser.add_argument("--json", action="store_true", help="emit JSON")
    inventory_parser.set_defaults(func=_cmd_inventory)

    profiles_parser = subparsers.add_parser("profiles", help="list available session profiles")
    profiles_parser.set_defaults(func=_cmd_profiles)

    session_parser = subparsers.add_parser("session", help="emit a concise session inventory summary")
    session_parser.set_defaults(func=_cmd_session)

    measure_parser = subparsers.add_parser("measure", help="measure discovered context overhead")
    measure_parser.add_argument("--profile", help="filter capabilities by profile")
    _add_target_argument(measure_parser)
    measure_parser.add_argument("--json", action="store_true", help="emit JSON")
    measure_parser.set_defaults(func=_cmd_measure)
    launch_parser = subparsers.add_parser(
        "launch",
        help="write a launch manifest and optionally execute a command",
    )
    launch_parser.add_argument("profile", help="profile name")
    _add_target_argument(launch_parser)
    launch_parser.add_argument("--command", help="launcher command with optional {profile}, {manifest}, {run_dir} placeholders")
    launch_parser.add_argument("--execute", action="store_true", help="execute the rendered command")
    launch_parser.add_argument("--run-dir", help="directory for the launch manifest")
    launch_parser.add_argument("--json", action="store_true", help="emit JSON")
    launch_parser.set_defaults(func=_cmd_launch)

    bench_parser = subparsers.add_parser(
        "bench",
        help="compare a profile's real session-start context with a baseline",
    )
    bench_parser.add_argument("profile", help="profile name")
    bench_parser.add_argument("--baseline", default="full", help="profile to compare against (default: full)")
    _add_target_argument(bench_parser)
    bench_parser.add_argument("--command", help="launcher command, as for launch")
    bench_parser.add_argument(
        "--runs",
        type=int,
        default=3,
        help="probes per profile; the run with the most context loaded is kept (default: 3)",
    )
    bench_parser.add_argument("--timeout", type=float, default=120, help="seconds to wait for each probe")
    bench_parser.add_argument("--json", action="store_true", help="emit JSON")
    bench_parser.set_defaults(func=_cmd_bench)

    apply_parser = subparsers.add_parser(
        "apply",
        help="write a profile into Claude Code or pi settings so new sessions, including Claude Desktop, start lean",
    )
    apply_parser.add_argument("profile", help="profile name")
    apply_parser.add_argument(
        "--scope",
        choices=SCOPES,
        help="project: .claude/settings.local.json in this folder (default); user: ~/.claude/settings.json for every "
        "folder. pi always uses its user settings",
    )
    _add_target_argument(apply_parser)
    apply_parser.add_argument("--dry-run", action="store_true", help="show what would change without writing")
    apply_parser.add_argument("--no-measure", action="store_true", help="skip the before/after measurement")
    apply_parser.add_argument("--timeout", type=float, default=120, help="seconds to wait for each /context probe")
    apply_parser.add_argument("--json", action="store_true", help="emit JSON")
    apply_parser.set_defaults(func=_cmd_apply)

    favorites_parser = subparsers.add_parser("favorites", help="choose what the favorites profile and @favorites keep")
    favorites_parser.add_argument(
        "action",
        nargs="?",
        default="list",
        choices=("list", "available", "pick", "add", "remove", "set"),
        help="list (default), available (what you can choose), pick (interactive), add, remove, or set (replace all)",
    )
    favorites_parser.add_argument("selectors", nargs="*", help="kind:name selectors, such as plugin:superpowers")
    favorites_parser.add_argument("--timeout", type=float, default=120, help="seconds to wait for the /context probe")
    favorites_parser.add_argument("--json", action="store_true", help="emit JSON")
    favorites_parser.set_defaults(func=_cmd_favorites)

    reset_parser = subparsers.add_parser("reset", help="undo apply and restore the previous settings")
    reset_parser.add_argument("--scope", choices=SCOPES, help="scope to reset (default: project)")
    _add_target_argument(reset_parser)
    reset_parser.set_defaults(func=_cmd_reset)

    status_parser = subparsers.add_parser("status", help="show which profile is applied")
    status_parser.add_argument("--json", action="store_true", help="emit JSON")
    status_parser.set_defaults(func=_cmd_status)

    doctor_parser = subparsers.add_parser("doctor", help="check local prerequisites")
    doctor_parser.add_argument("--json", action="store_true", help="emit JSON")
    doctor_parser.set_defaults(func=_cmd_doctor)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
