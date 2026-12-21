---
description: Make new sessions in this folder, including Claude Desktop, start lean by applying a ContextOS profile
argument-hint: "[profile] [--scope user]"
---

Apply a ContextOS profile through Claude Code settings so new sessions load only what the profile selects. This works in Claude Desktop, which cannot use `contextos launch`.

Arguments: `$ARGUMENTS`. The first word is the profile name; use `minimal` if none is given. Pass `--scope user` through only if the user wrote it.

1. If the user asked for `--scope user`, confirm first: it changes `~/.claude/settings.json` and affects every folder, not just this one.
2. Run `contextos apply <profile> [--scope user]`. It reads `/context` before and after, so it takes about 20 seconds.
3. Report what was turned off (plugins, skills, MCP servers, claude.ai connectors) and the session-start tokens before and after.
4. Tell the user this session is unchanged: they need to start a new session in this folder (a new Desktop session or a new terminal session) for the profile to take effect. To undo, run `/contextos:reset`.

The ContextOS plugin and its commands stay enabled, so `/contextos:reset` keeps working in lean sessions.
