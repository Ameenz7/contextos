---
description: Benchmark a ContextOS profile against full with Claude Code's /context
---

Run `contextos bench <profile> --json` using the profile the user names, or `minimal` by default. If the user names a baseline, add `--baseline <name>`. It starts Claude Code several times in print mode, so tell the user it takes about a minute.

Report the session-start tokens for both profiles, the tokens and percentage saved, and the categories with the largest differences. Say that rows marked "(deferred)" load only on demand and are not part of the total. If the output includes a variation warning, say that connectors loaded slowly and suggest a higher `--runs`.
