---
description: Make new sessions in this folder, including Claude Desktop, start lean by applying a ContextOS profile
argument-hint: "[profile] [--scope user]"
---

Apply a ContextOS profile through Claude Code settings so new sessions load only what the profile selects. This works in Claude Desktop, which cannot use `contextos launch`.

Arguments: `$ARGUMENTS`. The first word is the profile name; use `minimal` if none is given. See step 1 for `--scope user`.

1. Choose the scope. If the current folder path contains `scratch-workspaces`, this is a temporary Claude Desktop folder and new sessions will not reuse it, so only `--scope user` works. Say so. Before using `--scope user` for any reason, confirm with the user: it changes `~/.claude/settings.json` and affects every folder and the terminal, not just this session.
2. Run `contextos apply <profile> [--scope user]`. It reads `/context` before and after, so it takes about 20 seconds.
3. Report what was turned off (plugins, skills, MCP servers, claude.ai connectors, and Claude Desktop's own servers, such as its browser pane and artifacts tools). The before and after numbers are measured in the terminal, and Claude Desktop loads more, so do not present them as the Desktop numbers. Ask the user to run `/context` in a new Desktop session for the real one.
4. Tell the user this session is unchanged: they need to start a new session in this folder (a new Desktop session or a new terminal session) for the profile to take effect. To undo, run `/contextos:reset`.

The ContextOS plugin and its commands stay enabled, so `/contextos:reset` keeps working in lean sessions.
