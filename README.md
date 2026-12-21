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

You need Python 3.10+ and Claude Code on Linux, macOS or WSL.

**1. The `contextos` command** starts lean sessions from your terminal:

```bash
pipx install git+https://github.com/Ameenz7/contextos
```

No pipx? Run `sudo apt install pipx` (Debian/Ubuntu) or `brew install pipx` (macOS), then `pipx ensurepath`. Plain `pip install` is blocked on most modern Linux distributions and Homebrew Python.

To update later, run `pipx reinstall contextos`.

**2. The Claude Code plugin** (optional) adds `/contextos:*` commands, an audit agent and a session-start summary inside Claude Code. Type this in Claude Code:

```text
/plugin install Ameenz7/contextos                              # Claude Code v2.1.337+
/plugin install contextos --marketplace Ameenz7/contextos      # Claude Code v2.1.275+
```

The plugin can inspect, measure and prepare launches, but a lean session has to start from your terminal, so install the command too.

## Quickstart

Run these in your terminal, from your project folder:

```bash
cd ~/my-project
contextos bench minimal               # about a minute: how many tokens a lean session saves
contextos launch minimal --execute    # start Claude Code with only your project instructions
```

Inside that session, run `/context` to see the difference. Plain `claude` still starts your normal, full session.

| You want | Run |
|---|---|
| A focused session | `contextos launch minimal --execute` |
| Your usual session | `claude` |
| To see what's installed | `contextos inventory` |
| To preview a launch without starting it | `contextos launch minimal` |
| To check a profile still helps | `contextos bench <profile>` |

## Claude Desktop

Claude Desktop can't start sessions with launch flags, so use `apply`. It writes the profile into Claude Code's settings files, which Desktop and the terminal both read. Every **new** session then starts lean.

From inside Claude Desktop (with the plugin installed):

```text
/contextos:apply minimal                 # new sessions in this project folder start lean
/contextos:apply minimal --scope user    # every folder; needed for sessions without a project folder
/contextos:reset                         # undo (add --scope user if you used it)
```

Or from a terminal:

```bash
contextos apply minimal                  # this folder: .claude/settings.local.json
contextos apply minimal --scope user     # every folder: ~/.claude/settings.json
contextos status                         # what is applied where
contextos reset                          # restore exactly what apply changed
```

On a real install, `apply minimal` took session start from 25,600 to 12,800 tokens:

```text
Applied profile minimal to /home/you/project/.claude/settings.local.json
  plugins off (4): gitlab, ponytail, quiet-md, superpowers
  skills off (32): docs, docx, pptx, xlsx, dataviz, ...
  MCP servers off (2): claude-code-remote, hairline-ui
  claude.ai connectors off
Session start: 25,600 -> 12,800 tokens (12,800 saved).
```

### Keep your favorites

`minimal` turns everything off. To keep the things you use, choose them once with `/contextos:favorites` in Claude Desktop, or in a terminal:

```bash
contextos favorites pick                  # numbered list with token costs; type the numbers to keep
contextos favorites add plugin:superpowers bundled:code-review
contextos favorites remove bundled:code-review
contextos apply favorites                 # keep project instructions and your favorites
```

Favorites are saved in `~/.config/contextos/favorites.json` and work in every project. Use the `@favorites` selector to build on them in your own profiles:

```json
{ "name": "work", "include": ["instruction:*", "@favorites", "mcp_server:github"] }
```

After changing favorites, run `apply` again. In Claude Desktop you can keep connectors one by one by ID (`favorites available` shows their tools). In the terminal, keeping any connector keeps all of them. Synced plugins and single `bundled:` items work with `apply`, but not with `launch`.

### How apply works

| What | Setting |
|---|---|
| Plugins, including claude.ai-synced ones | `enabledPlugins: {"id": false}` |
| User, synced and built-in skills | `skillOverrides: {"name": "off"}` |
| MCP servers | `deniedMcpServers` |
| claude.ai connectors | `disableClaudeAiConnectors: true` |
| Servers and connectors that Claude Desktop adds itself | `permissions.deny: ["mcp__name"]` |
| Account plugins that Claude Desktop loads itself | `enabledPlugins: {"name@inline": false}` |
| Optional built-in tools: `Artifact` (about 12k tokens), `ArtifactComments`, `ArtifactData`, `ReportFindings`, `ScheduleWakeup` | `permissions.deny: ["Artifact"]` |

- It reads Claude Code's own `/context` to find what loads, so it sees synced plugins, synced skills and connectors that `inventory` can't.
- ContextOS stays enabled, so `/contextos:reset` always works.
- `reset` restores only the entries `apply` changed, and leaves the rest of your settings alone. Applying a different profile resets first.
- Built-in skills are also slash commands (`/init`, `/code-review`, `/loop`...). `minimal` turns them off. Add `"bundled:*"` to a profile to keep them.
- **Desktop sessions without a project folder** each get a new temporary folder, so a per-folder profile would never be used. There, use `--scope user`.
- Claude Desktop adds its own servers (browser pane, artifacts, session tools) and names connectors by ID. The terminal can't see them, so `apply` reads their names from your recent Desktop session logs. Open one Desktop session first, and run `apply` again if you add a connector. `desktop:*` keeps Desktop's own servers; `minimal` turns them off.
- Keep the optional tools with `tool:*`, or only artifacts with `tool:Artifact*`. Core tools such as Bash, Read and Edit are never turned off.
- Desktop loads claude.ai's synced skills (`docs`, `pdf`, ...) as one plugin, so keeping one of them keeps all of them there.
- What Desktop adds is remembered in `~/.config/contextos/desktop-seen.json` (names and token counts only), because lean sessions no longer mention it.
- Some things can't be turned off: the system prompt, core tools, and the instructions text of Desktop's servers (about 2k tokens).
- The printed token numbers are measured in the terminal. Run `/context` in a new Desktop session for its number.
- `apply` doesn't change the session you're in. Start a new one.

## Commands

| Command | What it does |
|---|---|
| `init` | Creates `.contextos/config.json` and a project `minimal` profile. |
| `inventory` | Lists discovered capabilities with their kind, scope and path. Add `--json` for JSON output. |
| `profiles` | Lists built-in and custom profiles. |
| `measure` | Counts and disk bytes per kind, with estimates labelled separately. Takes `--profile`. |
| `bench` | Runs a profile and a baseline (default `full`) through `/context` and compares their real token counts. |
| `apply` | Writes a profile into Claude Code settings so new sessions start lean, including in Claude Desktop. `--scope user` for every folder, `--dry-run` to preview. |
| `favorites` | Lists, picks, adds or removes what the `favorites` profile keeps. |
| `reset` / `status` | Undoes `apply` / shows what is applied. |
| `launch` | Writes a run manifest and renders the launch command. Dry run unless you pass `--execute`. |
| `doctor` | Checks Python and the Claude CLI, and shows where the optional config lives. |

Inside Claude Code, the plugin adds `/contextos:context`, `/contextos:inventory`, `/contextos:measure`, `/contextos:bench`, `/contextos:apply`, `/contextos:favorites`, `/contextos:reset`, `/contextos:launch`, the `@agent-contextos:context-auditor` subagent, and a `SessionStart` hook that prints a short inventory summary.

## Profiles

| Profile | Loads |
|---|---|
| `full` | Everything discovered, launched normally. |
| `minimal` | Project instructions and knowledge files only. |
| `instructions-only` | Project instructions only. |
| `favorites` | Project instructions, knowledge files and [your favorites](#keep-your-favorites). |

`minimal` removes every skill, plugin and MCP server. To keep the few you use, make your own profile.

### Make your own profile

**1. Find the names** of what you want to keep:

```bash
contextos inventory
```
```text
skill        user     simplify-code /home/you/.claude/skills/simplify-code/SKILL.md
mcp_server   user     github        /home/you/.claude.json
plugin       user     ponytail      /home/you/.claude/plugins/cache/ponytail/ponytail/5.4.0
```

**2. Create a profile file.** Use `.contextos/profiles/<name>.json` for one project, or `~/.config/contextos/profiles/<name>.json` for all your projects. A project profile overrides a user profile with the same name.

```json
{
  "name": "coding",
  "description": "Project instructions, one skill and GitHub.",
  "include": ["instruction:*", "knowledge:*", "skill:simplify-code", "mcp_server:github"]
}
```

**3. Check it and use it:**

```bash
contextos profiles                    # "coding" should be listed
contextos bench coding                # what it saves
contextos launch coding --execute
```

**Selector rules**
- Each entry is `kind:pattern`. The kinds are `skill`, `command`, `agent`, `mcp_server`, `plugin`, `hook`, `instruction`, `knowledge`, `bundled`, `connector` (claude.ai connectors) `desktop` (Claude Desktop's own servers) and `tool` (optional built-in tools). The last three are for `apply`.
- Patterns are shell-style wildcards: `skill:*` keeps all skills, and `skill:git-*` keeps skills whose names start with `git-`. A bare `*` keeps everything.
- `exclude` removes matches after `include`. For example, `"include": ["*"], "exclude": ["mcp_server:*"]` keeps everything except MCP servers.
- `bundled:*` keeps Claude Code's built-in skills, which isolated profiles turn off otherwise.
- Plugins synced from claude.ai can be selected with `apply` (for example `plugin:superpowers`). `launch` can't select them yet, and turns them off.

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
git clone https://github.com/Ameenz7/contextos && cd contextos
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m contextos --help    # run the CLI from the checkout
claude --plugin-dir .                         # load the plugin for one session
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
