---
description: Undo a ContextOS profile applied with /contextos:apply
argument-hint: "[--scope user]"
---

Run `contextos status`, then `contextos reset` (add `--scope user` if the user asked for it, or if `status` shows the profile is applied at user scope only). It restores exactly the settings that `apply` changed and leaves the rest of the settings file alone.

Tell the user which profile was removed and that new sessions in this folder will load everything again. This session is unchanged.
