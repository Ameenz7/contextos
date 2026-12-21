```text
 ▄███████▄     ██████╗ ██████╗ ███╗   ██╗████████╗███████╗██╗  ██╗████████╗ ██████╗ ███████╗
██▀     ▀▀    ██╔════╝██╔═══██╗████╗  ██║╚══██╔══╝██╔════╝╚██╗██╔╝╚══██╔══╝██╔═══██╗██╔════╝
██  ███████   ██║     ██║   ██║██╔██╗ ██║   ██║   █████╗   ╚███╔╝    ██║   ██║   ██║███████╗
██  ████      ██║     ██║   ██║██║╚██╗██║   ██║   ██╔══╝   ██╔██╗    ██║   ██║   ██║╚════██║
██▄  ░░  ▄▄   ╚██████╗╚██████╔╝██║ ╚████║   ██║   ███████╗██╔╝ ██╗   ██║   ╚██████╔╝███████║
 ▀███████▀     ╚═════╝ ╚═════╝ ╚═╝  ╚═══╝   ╚═╝   ╚══════╝╚═╝  ╚═╝   ╚═╝    ╚═════╝ ╚══════╝

              Load only the context each Claude Code session needs.
```

<p align="center">
  <a href="https://github.com/Ameenz7/contextos/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/Ameenz7/contextos/tests.yml?branch=main&style=flat-square&label=tests&color=2DD4BF" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2DD4BF?style=flat-square" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-2DD4BF?style=flat-square" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/dependencies-none-2DD4BF?style=flat-square" alt="No dependencies">
  <img src="https://img.shields.io/badge/Claude%20Code-plugin-2DD4BF?style=flat-square" alt="Claude Code plugin">
</p>

---

Every skill, plugin, MCP server and instruction file you install is added to the context of **every** Claude Code session, even when the task doesn't need it. ContextOS lets you choose what each session loads:

1. **Inventory** what is installed: skills, commands, agents, hooks, plugins, MCP servers, instructions and knowledge files.
2. **Profile** what a task needs, such as `minimal`, `docs`, or anything you define.
3. **Bench** the real saving with Claude Code's own `/context` report.
4. **Launch** Claude Code with only that profile, enforced with native CLI flags.

```text
$ contextos bench minimal
Category                       full     minimal     delta
System prompt                 2,800       1,900      -900
MCP tools                       678           0      -678
MCP tools (deferred)         40,900           0   -40,900
Skills                        8,300          92    -8,208
Messages                      4,800       1,100    -3,700
Total                        26,500      11,800   -14,700
minimal saves 14,700 tokens (55.5%) at session start compared with full.
```

<sub>Measured on one real installation. Your numbers depend on what you have installed, which is why `bench` exists.</sub>

## Install

**As a Claude Code plugin** (adds slash commands, an audit agent, and the `contextos` CLI on `PATH`):

```text
/plugin install Ameenz7/contextos                              # Claude Code v2.1.337+
/plugin install contextos --marketplace Ameenz7/contextos      # Claude Code v2.1.275+
```

**As a standalone CLI** (Python 3.10+, no dependencies):

```bash
git clone https://github.com/Ameenz7/contextos && cd contextos
python -m pip install -e .
```

**To try it without installing:**

```bash
claude --plugin-dir /path/to/contextos           # load the plugin for one session
PYTHONPATH=src python -m contextos inventory     # run the CLI from the checkout
```

## Quickstart

```bash
contextos init                 # create .contextos/config.json and a minimal profile
contextos inventory            # see what's installed
contextos bench minimal        # measure the saving against `full`
contextos launch minimal       # preview the launch command (dry run)
contextos launch minimal --execute
```

## Commands

| Command | What it does |
|---|---|
| `init` | Creates `.contextos/config.json` and a project `minimal` profile. |
| `inventory` | Lists discovered capabilities with their kind, scope and path. Add `--json` for JSON output. |
| `profiles` | Lists built-in and custom profiles. |
| `measure` | Counts and disk bytes per kind, with estimates labelled separately. Takes `--profile`. |
| `bench` | Runs a profile and a baseline (default `full`) through `/context` and compares their real token counts. |
| `launch` | Writes a run manifest and renders the launch command. Dry run unless you pass `--execute`. |
| `doctor` | Checks Python and the Claude CLI, and shows where the optional config lives. |

Inside Claude Code, the plugin adds `/contextos:context`, `/contextos:inventory`, `/contextos:measure`, `/contextos:bench`, `/contextos:launch`, the `@agent-contextos:context-auditor` subagent, and a `SessionStart` hook that prints a short inventory summary.

## Profiles

| Profile | Loads |
|---|---|
| `full` | Everything discovered, launched normally. |
| `minimal` | Project instructions and knowledge files only. |
| `instructions-only` | Project instructions only. |

Define your own in `.contextos/profiles/*.json` (project) or `~/.config/contextos/profiles/*.json` (user). A project profile overrides a user profile with the same name.

```json
{
  "name": "docs",
  "description": "Documentation work with selected skills.",
  "include": ["instruction:*", "skill:docs", "skill:markdown"],
  "exclude": ["plugin:*", "mcp_server:*"]
}
```

Selectors use `kind:pattern`, and `*` matches everything. The kinds are `skill`, `command`, `agent`, `mcp_server`, `plugin`, `hook`, `instruction`, `knowledge` and `bundled`.

## How launch enforcement works

`contextos launch PROFILE` writes `.contextos/runs/<timestamp>-<profile>/manifest.json`, which records the selected capabilities, measurements and exact arguments. A profile that selects everything launches Claude Code unchanged. Any other profile is isolated using Claude Code's own flags:

| What | How |
|---|---|
| Your settings files | Ignored with `--setting-sources ""`. A generated file is passed with `--settings` instead. |
| Skills, commands, agents, hooks | Copied into a session-only plugin, `contextos-session-<profile>`, loaded with `--plugin-dir`. |
| MCP servers | Selected servers go in a private `mcp.json` passed with `--mcp-config`. `--strict-mcp-config` blocks all others, including `~/.claude.json` servers and connectors. |
| Installed plugins | Turned on or off with `enabledPlugins`. Built-in plugins are left alone. |
| Instructions and knowledge | Appended with `--append-system-prompt-file`. |
| Auto memory, bundled skills | Turned off, unless the profile includes `bundled:*`. |

`--execute` refuses to start if it can't read `claude plugin list`, so a session never starts with partial enforcement. Review the rendered command before running it.

The launcher command is set in `.contextos/config.json` and supports `{profile}`, `{manifest}` and `{run_dir}` placeholders. The launched process receives `CONTEXTOS_PROFILE`, `CONTEXTOS_MANIFEST`, `CONTEXTOS_RUN_DIR`, and the paths of any generated files.

```json
{ "version": 1, "launcher": { "command": "claude" } }
```

## Measured vs. estimated

- **`bench`** reports Claude Code's own token counts. It runs the profile's exact launch arguments with `-p /context`, so it also counts what ContextOS can't inventory, like system tools, connectors and claude.ai-synced skills. Rows marked *(deferred)* load only when used and aren't part of the session-start total. Connectors load in the background, so `bench` probes each profile 3 times (`--runs N`), keeps the run with the most context loaded, and warns if the runs disagree by more than 5%. Each result is saved in the run's manifest under `benchmark`.
- **`measure`** works offline. Counts and disk bytes are measured; character-based figures are labelled as estimates.
- **Privacy.** Discovery records paths and metadata only. It never outputs MCP server arguments, hook commands or other config values.

## What ContextOS doesn't do

- Remove or change Claude Code's system prompt.
- Control prompt caching or subscription usage.
- Unload plugins or connectors from a session that is already running.
- Promise a fixed saving. Run `bench` on your own setup.

## Development

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

```text
src/contextos/     cli, discovery, profiles, launch, bench, measure, config, models, session
.claude-plugin/    plugin and marketplace manifests
commands/ skills/ agents/ hooks/ bin/    plugin components
assets/            logo.svg, icon.png (plugin icon)
tests/             unittest suite
```

## License

[MIT](LICENSE)
