---
description: Choose the plugins, skills and connectors to keep, then start new sessions with only those
argument-hint: "[selectors to add, such as plugin:superpowers]"
---

Help the user choose their ContextOS favorites. Arguments: `$ARGUMENTS`.

1. If the arguments contain `kind:name` selectors, run `contextos favorites add <selectors>` and go to step 4.
2. Otherwise run `contextos favorites available --json`. It lists everything that can be kept, with its source, token cost, and whether it is already a favorite.
3. Ask the user what to keep. Use the AskUserQuestion tool with multiple selection if it is available: one question for plugins, one for connectors and MCP servers, one for Claude Desktop's own servers (`desktop:`) optional tools (`tool:`, where `tool:Artifact*` is needed to publish artifacts) and built-in commands (`bundled:`), and one for skills. Each question fits only a few options, so show the likeliest ones with their token cost, and list the remaining names in your message so the user can type them. Mark current favorites. Do not choose for the user. Save the full selection, including current favorites they want to keep, with `contextos favorites set <selectors>`. If they want to keep nothing, suggest `/contextos:apply minimal` instead.
4. Show the saved list and ask whether to apply it now. If the folder path contains `scratch-workspaces`, it is a temporary Claude Desktop folder: only `contextos apply favorites --scope user` works, which affects every folder and the terminal, so confirm that. Otherwise run `contextos apply favorites`. Report the session-start tokens before and after.
5. Say that this session is unchanged and a new session is needed. `/contextos:reset` undoes it.

Claude Desktop names connectors by ID (`connector:757a73a4-...`). Use the `tools` field to tell the user which service each one is, and keep them one by one with that selector. In the terminal, keeping any connector keeps all of them.
