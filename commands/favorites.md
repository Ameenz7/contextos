---
description: Choose the plugins, skills and connectors to keep, then start new sessions with only those
argument-hint: "[selectors to add, such as plugin:superpowers]"
---

Help the user choose their ContextOS favorites. Arguments: `$ARGUMENTS`.

1. If the arguments contain `kind:name` selectors, run `contextos favorites add <selectors>` and go to step 4.
2. Otherwise run `contextos favorites available --json`. It lists everything that can be kept, with its source, token cost, and whether it is already a favorite.
3. Ask the user what to keep. Use the AskUserQuestion tool with multiple selection if it is available: one question for plugins, one for connectors and MCP servers, one for built-in commands (`bundled:`), and one for skills. Each question fits only a few options, so show the likeliest ones with their token cost, and list the remaining names in your message so the user can type them. Mark current favorites. Do not choose for the user. Save the full selection, including current favorites they want to keep, with `contextos favorites set <selectors>`. If they want to keep nothing, suggest `/contextos:apply minimal` instead.
4. Show the saved list and ask whether to apply it to this folder now. If yes, run `contextos apply favorites` and report the session-start tokens before and after.
5. Say that this session is unchanged and a new session is needed. `/contextos:reset` undoes it.

`connector:*` keeps all claude.ai connectors; they cannot be kept one by one.
