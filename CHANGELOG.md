# Changelog

## 1.3.2

### Changed
- The README starts with how to use ContextOS in pi, and its header displays correctly on pi's package page.

## 1.3.1

### Changed
- The pi package is ready for npm as `pi-contextos`. `apply` keeps it on under that name too.

## 1.3.0

### Added
- `inventory` and `measure` accept `--target pi` to inspect the pi coding agent. Claude Code stays the default.
- `launch PROFILE --target pi` starts one pi session with only what the profile selects.
- `bench PROFILE --target pi` estimates the tokens a profile saves in pi, without sending a request.
- `apply PROFILE --target pi` and `reset --target pi` turn resources off for every new pi session and undo it.
- pi package: `pi install git:github.com/Ameenz7/contextos` adds a `/contextos` command to pi. `apply` never turns it off.
- `extension`, `package` and `prompt` selector kinds for pi.

### Fixed
- Editing a settings file keeps its permissions, and keeps it a symlink if it was one.

## 1.2.2

### Added
- `apply` turns off optional built-in tools that load in every session. `Artifact` alone is about 12k tokens. Keep them with the new `tool` selector kind, such as `tool:Artifact*`. This also applies to existing custom profiles and `favorites` the next time you apply them.

### Fixed
- Account plugins that Claude Desktop loads itself (`superpowers`, `anthropic-skills`, ...) and their startup hooks are now turned off, as are Desktop's own built-in skills.
- Re-applying a profile no longer forgets Desktop servers that lean sessions stopped mentioning.
- ContextOS's own `/context` probes no longer count as Desktop sessions.

## 1.2.1

### Fixed
- `apply` now works in Claude Desktop sessions. Desktop injects its own MCP servers and connectors, which ignore `deniedMcpServers` and `disableClaudeAiConnectors`. Their names are now read from recent Desktop session logs and turned off with `permissions.deny`.
- `apply` refuses to write into a temporary Desktop scratch folder, where no later session would use it, and points to `--scope user`.
- Token numbers from `apply` are labelled as terminal measurements.

### Added
- `desktop` selector kind for Claude Desktop's own servers, and per-connector selection in Desktop.

## 1.2.0

### Added
- `contextos apply PROFILE` makes new sessions start lean through Claude Code settings files, so it works in Claude Desktop. It turns off unselected plugins (including claude.ai-synced ones), skills (`skillOverrides`), MCP servers (`deniedMcpServers`) and claude.ai connectors (`disableClaudeAiConnectors`), and measures the result.
- `contextos reset` restores exactly the entries `apply` changed. `contextos status` shows what is applied.
- `--scope user` applies to every folder through `~/.claude/settings.json`.
- `/contextos:apply` and `/contextos:reset` plugin commands.
- `contextos favorites` and `/contextos:favorites` choose what to keep, with token costs. The new `favorites` profile and `@favorites` selector use that list.
- `connector` selector kind.

## 1.1.0

### Added
- `contextos bench PROFILE` compares a profile with a baseline (default `full`) using Claude Code's own `/context` report, and saves the result in each run's manifest.
- `bench --runs N` (default 3) keeps the most complete probe and warns when runs differ, because connectors load in the background.
- `/contextos:bench` plugin command.
- New logo: ASCII art README header and a matching plugin icon.
- GitHub Actions test matrix for Python 3.10–3.13 on Linux and macOS.

### Fixed
- Isolated launches now pass `--strict-mcp-config`, so MCP servers from `~/.claude.json` and claude.ai connectors no longer leak into restricted profiles.
- Inventory reads installed plugins from `~/.claude/plugins/installed_plugins.json` instead of listing Claude Code's internal plugin folders as plugins.
- `doctor` no longer fails when the optional project or user config is missing.
- Removed accidentally committed `__pycache__` files and added a `.gitignore`.

## 1.0.0

- Initial release: inventory, profiles, measure, launch enforcement, and the Claude Code plugin.
