# ContextOS

ContextOS is a local-first context orchestration layer for Claude Code. It inventories installed skills, MCP servers, plugins, hooks, project instructions, and reusable knowledge; measures what can be measured; and helps launch Claude Code with a task-appropriate session profile.

ContextOS ships as both a stdlib-only Python CLI and a native Claude Code plugin. It does not replace Claude Code's native capabilities and does not attempt to unload plugins or connectors after a session starts.

## Claude Code plugin

The repository root is a native plugin named `contextos`.

Validate and load it for one session:

```bash
claude plugin validate /path/to/contextos
claude --plugin-dir /path/to/contextos
```

For a persistent install from GitHub in a terminal session, use Claude Code v2.1.337 or later:

```text
/plugin install Ameenz7/contextos
```

Or install through the repository marketplace on Claude Code v2.1.275 or later:

```text
/plugin install contextos --marketplace Ameenz7/contextos
```

The plugin provides:

- `/contextos:context` for guided context orchestration.
- `/contextos:inventory`, `/contextos:measure`, and `/contextos:launch` commands.
- `@agent-contextos:context-auditor` for context audits.
- A `contextos` executable on `PATH` while the plugin is enabled.
- A `SessionStart` hook that prints a concise inventory summary.

## Non-goals

- Removing Claude's internal system prompt.
- Controlling server-side prompt-cache policy or subscription usage.
- Dynamically unloading every plugin after launch.
- Measuring hidden context components that Claude Code does not expose.
- Promising fixed token savings before benchmarking a real installation.

## Requirements

- Python 3.10 or newer.
- Claude Code on Linux, macOS, or WSL for actual sessions.

## Install

```bash
python -m pip install -e .
```

For development without installing, use `PYTHONPATH=src`.

## Quickstart

```bash
contextos init
contextos inventory
contextos profiles
contextos measure --profile minimal
contextos bench minimal
contextos launch minimal
```

Without installing:

```bash
PYTHONPATH=src python -m contextos inventory --json
```

## Commands

- `init`: create `.contextos/config.json` and a project `minimal` profile.
- `inventory`: discover capabilities and report paths, scopes, and counts.
- `profiles`: list built-in and custom profiles.
- `measure`: report measured counts and disk bytes separately from estimates.
- `bench`: start Claude Code with a profile and a baseline (default `full`), capture `/context` from each, and report the real token difference by category. Results are saved in each run's manifest under `benchmark`.
- `launch`: write a launch manifest and render a launcher command. Dry-run is the default; pass `--execute` to run the command.
- `doctor`: check Python, the Claude CLI, and ContextOS config locations.

## Profiles

Built-in profiles:

- `full`: all discovered capabilities.
- `minimal`: project instructions and reusable knowledge only.
- `instructions-only`: project instructions only.

Custom profiles live in `.contextos/profiles/*.json` or `~/.config/contextos/profiles/*.json`. Project profiles override user profiles with the same name.

```json
{
  "name": "docs",
  "description": "Documentation work with selected skills.",
  "include": ["instruction:*", "skill:docs", "skill:markdown"],
  "exclude": ["plugin:*", "mcp_server:*"]
}
```

Selectors use `kind:pattern`; `*` selects everything. Supported kinds are `skill`, `command`, `agent`, `mcp_server`, `plugin`, `hook`, `instruction`, `knowledge`, and `bundled`.

## Launch enforcement

`contextos launch PROFILE` writes `.contextos/runs/<timestamp>-<profile>/manifest.json` containing the selected capabilities, measurements, and exact launch arguments.

- `full` and other unrestricted profiles launch Claude Code normally.
- Isolated profiles disable the original user, project, and local setting sources with `--setting-sources ""` and explicitly load only selected capabilities:
  - selected skills, commands, agents, and hooks are copied into a session-only plugin named `contextos-session-<profile>`;
  - selected MCP servers are written to a private `mcp.json` and passed with `--mcp-config`;
  - selected instructions and knowledge are appended with `--append-system-prompt-file`;
  - auto memory is disabled, and bundled skills are disabled unless the profile includes `bundled:*`;
  - non-builtin plugins are enabled or disabled through `enabledPlugins`; builtin plugins are preserved.
- `--execute` requires successful plugin introspection. If Claude Code is missing or its plugin list cannot be read, launch stops instead of starting with incomplete enforcement.

The rendered command supports `{profile}`, `{manifest}`, and `{run_dir}` placeholders. The environment also receives `CONTEXTOS_PROFILE`, `CONTEXTOS_MANIFEST`, `CONTEXTOS_RUN_DIR`, and the generated settings, session plugin, MCP config, and prompt file paths when present.

Set the launcher command in `.contextos/config.json`:

```json
{
  "version": 1,
  "launcher": {
    "command": "claude"
  }
}
```

Session-only components are namespaced under `contextos-session-<profile>`. Installed plugins are enabled or disabled as a whole. Review the rendered arguments before using `--execute`.

## Measurement semantics

Measured values come from the filesystem and discovered config structure: capability counts, scopes, and disk bytes. Estimates are explicitly labeled, such as active skill metadata characters and instruction characters.

`contextos bench PROFILE` replaces estimates with Claude Code's own numbers. It runs the profile's exact launch arguments plus `-p /context`, so the result includes everything Claude Code loads: system tools, connectors, synced skills and anything else ContextOS does not inventory. Rows marked "(deferred)" load only on demand and are not part of the session-start total. Example output:

```text
Category                       full     minimal     delta
System prompt                 2,800       1,900      -900
MCP tools (deferred)         40,900           0   -40,900
Skills                        8,300          92    -8,208
Total                        26,500      11,800   -14,700
minimal saves 14,700 tokens (55.5%) at session start compared with full.
```

Numbers depend on the installation; benchmark your own before relying on a profile.

The inventory also reports components ContextOS cannot measure, including Claude's internal system prompt, server-side prompt caching, and session conversation history.

Discovery reports paths and metadata only. It does not emit MCP server arguments, hook commands, or other config values.

## Development

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m contextos --help
```

## Project layout

```text
src/contextos/
  cli.py          command-line interface
  config.py       user and project configuration
  discovery.py    capability inventory
  launch.py       launch plans and manifests
  measure.py      measured values and estimates
  models.py       inventory data models
  profiles.py     profile loading and selection
  session.py      SessionStart inventory summary
.claude-plugin/   plugin manifest
bin/contextos     plugin executable
commands/         plugin slash commands
hooks/            plugin hook configuration
skills/           plugin skills
agents/           plugin subagents
tests/            unittest suite
```
