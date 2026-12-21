---
name: context
description: Inventory Claude Code capabilities, measure context overhead, and choose a session profile. Use when asked about context usage, installed skills, MCP servers, plugins, hooks, or launch profiles.
---

# ContextOS

Use the `contextos` executable to inspect the current project.

- Run `contextos inventory --json` for the full capability inventory.
- Run `contextos measure --profile minimal` for measured counts and estimates.
- Run `contextos bench minimal` to compare real session-start tokens against `full` with Claude Code's `/context` (takes about a minute).
- Run `contextos profiles` to list session profiles.
- Run `contextos launch minimal` to write an isolated launch configuration without executing a command.
- Run `contextos doctor` to check prerequisites.

Do not execute launcher commands unless the user explicitly asks. Do not print secrets or config values.
