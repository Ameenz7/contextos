from __future__ import annotations

import argparse
import json
import shlex
import shutil
import sys
from pathlib import Path

from . import __version__
from .bench import compare_reports, probe_repeatedly, record_benchmark
from .config import load_config, project_config_dir, user_config_dir, write_project_config
from .discovery import discover
from .launch import (
    build_launch_plan,
    default_run_dir,
    execute_launch_plan,
    materialize_launch_plan,
)
from .measure import measure_inventory
from .profiles import get_profile, load_profiles, select_capabilities
from .session import main as session_main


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
    inventory = discover()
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
    inventory = discover()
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
    inventory = discover()
    profiles = load_profiles()
    profile = get_profile(args.profile, profiles)
    command = _launcher_command(args)
    plan = build_launch_plan(profile, inventory, command)
    run_dir = Path(args.run_dir) if args.run_dir else default_run_dir(profile.name)
    manifest, argv, env = materialize_launch_plan(
        plan,
        run_dir,
        require_enforcement=args.execute,
    )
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


def _launcher_command(args) -> str:
    launcher = load_config().get("launcher", {})
    default_command = launcher.get("command", "claude") if isinstance(launcher, dict) else "claude"
    return args.command or default_command


_VARIATION_WARNING_PERCENT = 5.0


def _benchmark_profile(name, inventory, profiles, command, args):
    profile = get_profile(name, profiles)
    plan = build_launch_plan(profile, inventory, command)
    manifest, argv, env = materialize_launch_plan(plan, default_run_dir(profile.name), require_enforcement=True)
    report = probe_repeatedly(argv, env, runs=args.runs, timeout=args.timeout)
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
    inventory = discover()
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
    print(f"Manifests: {baseline_manifest} {profile_manifest}")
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="contextos", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="create project ContextOS configuration")
    init_parser.add_argument("--force", action="store_true", help="overwrite existing files")
    init_parser.set_defaults(func=_cmd_init)

    inventory_parser = subparsers.add_parser("inventory", help="discover installed capabilities")
    inventory_parser.add_argument("--json", action="store_true", help="emit JSON")
    inventory_parser.set_defaults(func=_cmd_inventory)

    profiles_parser = subparsers.add_parser("profiles", help="list available session profiles")
    profiles_parser.set_defaults(func=_cmd_profiles)

    session_parser = subparsers.add_parser("session", help="emit a concise session inventory summary")
    session_parser.set_defaults(func=_cmd_session)

    measure_parser = subparsers.add_parser("measure", help="measure discovered context overhead")
    measure_parser.add_argument("--profile", help="filter capabilities by profile")
    measure_parser.add_argument("--json", action="store_true", help="emit JSON")
    measure_parser.set_defaults(func=_cmd_measure)
    launch_parser = subparsers.add_parser(
        "launch",
        help="write a launch manifest and optionally execute a command",
    )
    launch_parser.add_argument("profile", help="profile name")
    launch_parser.add_argument("--command", help="launcher command with optional {profile}, {manifest}, {run_dir} placeholders")
    launch_parser.add_argument("--execute", action="store_true", help="execute the rendered command")
    launch_parser.add_argument("--run-dir", help="directory for the launch manifest")
    launch_parser.add_argument("--json", action="store_true", help="emit JSON")
    launch_parser.set_defaults(func=_cmd_launch)

    bench_parser = subparsers.add_parser(
        "bench",
        help="compare a profile's real session-start context with a baseline using /context",
    )
    bench_parser.add_argument("profile", help="profile name")
    bench_parser.add_argument("--baseline", default="full", help="profile to compare against (default: full)")
    bench_parser.add_argument("--command", help="launcher command, as for launch")
    bench_parser.add_argument(
        "--runs",
        type=int,
        default=3,
        help="probes per profile; the run with the most context loaded is kept (default: 3)",
    )
    bench_parser.add_argument("--timeout", type=float, default=120, help="seconds to wait for each /context probe")
    bench_parser.add_argument("--json", action="store_true", help="emit JSON")
    bench_parser.set_defaults(func=_cmd_bench)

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
