# ContextOS reference

The details behind the [README](../README.md).

## Commands

| Command | What it does |
|---|---|
| `init` | Creates `.contextos/config.json` and a project `minimal` profile. |
| `inventory` | Lists discovered capabilities with their kind, scope and path. Add `--json` for JSON output, or `--target pi` to [inspect pi](#pi). |
| `profiles` | Lists built-in and custom profiles. |
| `measure` | Counts and disk bytes per kind, with estimates labelled separately. Takes `--profile` and `--target pi`. |
| `bench` | Runs a profile and a baseline (default `full`) through `/context` and compares their real token counts. |
| `apply` | Writes a profile into Claude Code settings so new sessions start lean, including in Claude Desktop. `--scope user` for every folder, `--dry-run` to preview. |
| `favorites` | Lists, picks, adds or removes what the `favorites` profile keeps. |
| `reset` / `status` | Undoes `apply` / shows what is applied. |
| `launch` | Writes a run manifest and renders the launch command. Dry run unless you pass `--execute`. |
| `doctor` | Checks Python and the Claude CLI, and shows where the optional config lives. |

Inside Claude Code, the plugin adds `/contextos:context`, `/contextos:inventory`, `/contextos:measure`, `/contextos:bench`, `/contextos:apply`, `/contextos:favorites`, `/contextos:reset`, `/contextos:launch`, the `@agent-contextos:context-auditor` subagent, and a `SessionStart` hook that prints a short inventory summary.

## How `apply` works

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

## Profiles

| Profile | Loads |
|---|---|
| `full` | Everything discovered, launched normally. |
| `minimal` | Project instructions and knowledge files only. |
| `instructions-only` | Project instructions only. |
| `favorites` | Project instructions, knowledge files and [your favorites](#keep-your-favorites). |

`minimal` removes every skill, plugin and MCP server. To keep the few you use, make your own profile.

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

## pi

`inventory --target pi` and `measure --target pi` inspect the [pi coding agent](https://pi.dev) instead of Claude Code. Both only read files. `launch PROFILE --target pi` starts pi with only what the profile selects. `bench PROFILE --target pi` estimates what that saves, and `apply PROFILE --target pi` uses it for every new session.

They list skills, prompt templates (`prompt`), extensions (`extension`), packages (`package`), MCP servers and instruction files, from `~/.pi/agent` (or `PI_CODING_AGENT_DIR`), the project's `.pi` folder, `.agents/skills` and installed packages. Package filters and disabled resources in pi's settings are respected.

- Project resources are listed even if you haven't trusted the project in pi yet.
- Tools that extensions and MCP servers register can't be measured from files, so they're reported as unmeasurable.
- Ignore files, brace globs and package entries with `autoload: false` aren't applied.

### Inside pi

`pi install git:github.com/Ameenz7/contextos` adds one command, `/contextos`, which runs this CLI with `--target pi`:

| Command | What it does |
|---|---|
| `/contextos apply PROFILE` | Shows what would be turned off and asks before applying it |
| `/contextos reset` | Undoes it |
| `/contextos bench PROFILE` | Estimates the saving |
| `/contextos inventory`, `measure`, `profiles`, `status` | Same as the CLI commands |
| `/contextos favorites [add\|remove SELECTOR...]` | Shows or edits your favorites, such as `package:pi-web-access` |

It adds nothing to the model's context, and `apply` never turns it off. `launch` is only available in the terminal, and so is the `favorites pick` list, which covers Claude Code only.

### Launch pi with a profile

```bash
contextos launch minimal --target pi --execute
```

This affects one session and doesn't change pi's settings. It turns off pi's own discovery with `--no-extensions`, `--no-skills` and `--no-prompt-templates`, then names each selected file. Use `--command` to pass more pi options; the launcher in `config.json` is only for Claude Code.

- `package:NAME` selects everything the package provides. Leave parts out with `exclude`.
- If no MCP server is selected, MCP support is off. Otherwise unselected servers still connect, but their tools are hidden.
- `SYSTEM.md` always loads, and so does `APPEND_SYSTEM.md` when no instructions are selected.
- A project's own extensions, skills, prompts and packages are refused until you trust the folder in pi.
- Turning off an extension also turns off any model provider it adds.

### Benchmark a profile in pi

```bash
contextos bench minimal --target pi
```

This starts pi with each profile's exact launch arguments and a small ContextOS extension. The extension reads the first request pi builds, then stops pi before the request is sent, so the benchmark itself spends no model tokens. pi must be logged in, because it checks that before building a request.

- Token counts are estimates: characters divided by 4, as pi does. Real counts depend on the model and can be noticeably higher, so rely on the percentage more than the totals.
- Your other extensions run as usual during the benchmark. One that calls a model by itself could still spend tokens.
- Only sizes are saved in the manifest, never the prompt text.

### Apply a profile to pi

```bash
contextos apply minimal --target pi --dry-run   # show what would be turned off
contextos apply minimal --target pi
contextos reset --target pi
```

| What | Setting in `~/.pi/agent` |
|---|---|
| Package resources | `packages` filters in `settings.json` |
| Your own extensions, skills and prompts | `-path` entries in `settings.json` |
| MCP, if the profile has no `mcp_server` selector | `-builtin:mcp` in `settings.json` |
| Single MCP servers | `enabled: false` in `mcp.json` |

- It always applies to every folder. A project's own `.pi` resources still load there.
- `reset` undoes only these edits, so packages you add or update in the meantime are kept. Copies of both files from before `apply` are in `~/.config/contextos/pi-backup`.
- Anything you install after `apply` is on until you apply again.
- Instruction files such as `AGENTS.md` always load, because pi has no setting for them.
- `inventory`, `launch` and `bench` only see what's still on. Run `reset` first to compare with your full setup.
- Close other pi sessions first if you change settings in them, so they don't write at the same moment.

## Measured vs. estimated

- **`bench`** reports Claude Code's own token counts. It runs the profile's exact launch arguments with `-p /context`, so it also counts what ContextOS can't inventory, like system tools, connectors and claude.ai-synced skills. Rows marked *(deferred)* load only when used and aren't part of the session-start total. Connectors load in the background, so `bench` probes each profile 3 times (`--runs N`), keeps the run with the most context loaded, and warns if the runs disagree by more than 5%. Each result is saved in the run's manifest under `benchmark`.
- **`measure`** works offline. Counts and disk bytes are measured; character-based figures are labelled as estimates.
- **Privacy.** Discovery records paths and metadata only. It never outputs MCP server arguments, hook commands or other config values.
