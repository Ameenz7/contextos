import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from contextos.apply import _merge, _unmerge, apply_profile, live_capabilities, plan_settings
from contextos.desktop import desktop_inventory, desktop_servers, is_scratch_folder
from contextos.models import Inventory
from contextos.profiles import Profile

TOOLS = ["Artifact", "ArtifactComments", "ArtifactData", "ReportFindings", "ScheduleWakeup"]
GITLAB = "757a73a4-e32d-4460-a8ca-76027af89e1e"
DOCS = "1a59c906-04da-521d-bda7-7f71b9f9e01c"
CONTEXT = f"""## Context Usage

### MCP Tools

| Tool | Server | Tokens |
|------|--------|--------|
| mcp__{GITLAB}__add_branch | {GITLAB} | 300 |
| mcp__{GITLAB}__add_commit | {GITLAB} | 1.2k |
| mcp__visualize__show | visualize | < 20 |

### Skills

| Skill | Source | Tokens |
|-------|--------|--------|
| anthropic-skills:docs | Plugin (anthropic-skills) | ~340 |
| demo:run | Plugin (demo) | < 20 |
| contextos:apply | Plugin (contextos) | ~40 |
| ship | Built-in | ~130 |
"""


class DesktopTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("XDG_CONFIG_HOME", None)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)

    def write_log(self, name, entrypoint, records):
        path = self.home / ".claude" / "projects" / "p" / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [{"type": "user", "entrypoint": entrypoint}, *records]
        path.write_text("\n".join(json.dumps(line) for line in lines) + "\nnot json mcp__x__y\n", encoding="utf-8")

    def write_desktop_session(self):
        self.write_log("a", "claude-desktop", [
            {"type": "attachment", "attachment": {
                "addedNames": ["WebFetch", f"mcp__{DOCS}__batch", "mcp__ccd_view__close_pane", "mcp__plugin_demo_srv__go"],
                "inlineTools": [{"name": "mcp__terminal__read_terminal"}],
            }},
            {"type": "system", "content": CONTEXT},
            {"type": "user", "message": {"content": "talking about mcp__invented__tool"}},
        ])
        self.write_log("b", "cli", [{"type": "attachment", "attachment": {"addedNames": ["mcp__cli_only__x"]}}])

    def capabilities(self):
        plugins = [{"id": "demo@market", "enabled": True}]
        return live_capabilities("", plugins, Inventory(), desktop_inventory(self.home))

    def test_reads_only_desktop_sessions_and_tool_lists(self):
        self.assertEqual(desktop_servers(self.home), {})
        self.write_desktop_session()
        servers = desktop_servers(self.home)
        self.assertEqual(set(servers), {GITLAB, DOCS, "visualize", "ccd_view", "terminal", "plugin_demo_srv"})
        self.assertEqual(servers[GITLAB], {"tools": ["add_branch", "add_commit"], "tokens": 1500})
        self.assertIsNone(servers[DOCS]["tokens"])

    def test_minimal_denies_desktop_servers(self):
        self.write_desktop_session()
        changes = plan_settings(Profile(name="minimal", include=["instruction:*"]), self.capabilities())
        self.assertEqual(
            set(changes["permissions"]["deny"]),
            {f"mcp__{GITLAB}", f"mcp__{DOCS}", "mcp__visualize", "mcp__ccd_view", "mcp__terminal", *TOOLS},
        )
        self.assertEqual(
            changes["enabledPlugins"],
            {"demo@market": False, "demo@inline": False, "anthropic-skills@inline": False},
        )
        self.assertEqual(changes["skillOverrides"], {"ship": "off"})
        self.assertTrue(changes["disableClaudeAiConnectors"])

    def test_one_connector_and_desktop_servers_can_be_kept(self):
        self.write_desktop_session()
        changes = plan_settings(Profile(name="p", include=[f"connector:{GITLAB}", "desktop:*", "tool:*"]), self.capabilities())
        self.assertEqual(changes["permissions"]["deny"], [f"mcp__{DOCS}"])
        self.assertNotIn("disableClaudeAiConnectors", changes)

    def test_keeping_a_synced_skill_keeps_its_desktop_plugin(self):
        report = "### Skills\n\n| docs | claude.ai sync | ~340 |\n| pdf | claude.ai sync | ~150 |\n"
        capabilities = live_capabilities(report, [], Inventory(), {"servers": {}, "plugins": ["anthropic-skills"], "skills": []})
        changes = plan_settings(Profile(name="p", include=["skill:docs"]), capabilities)
        self.assertNotIn("enabledPlugins", changes)
        self.assertEqual(changes["skillOverrides"], {"pdf": "off"})

    def test_seen_items_survive_when_logs_no_longer_show_them(self):
        self.write_desktop_session()
        before = desktop_inventory(self.home, remember=True)
        for log in (self.home / ".claude" / "projects").glob("*/*.jsonl"):
            log.unlink()
        self.assertEqual(desktop_inventory(self.home), before)
        next((self.home / ".config").glob("*/desktop-seen.json")).write_text("{broken", encoding="utf-8")
        self.assertEqual(desktop_inventory(self.home), {"servers": {}, "plugins": [], "skills": []})

    def test_deny_rules_are_undone_exactly(self):
        for original in ({}, {"permissions": {"allow": ["Bash(ls)"]}}, {"permissions": {"deny": ["mcp__a"]}}):
            settings = json.loads(json.dumps(original))
            undo = _merge(settings, {"permissions": {"deny": ["mcp__a", "mcp__b"]}})
            self.assertEqual(settings["permissions"]["deny"], ["mcp__a", "mcp__b"])
            _unmerge(settings, json.loads(json.dumps(undo)))
            self.assertEqual(settings, original)

    def test_scratch_folder_is_refused(self):
        folder = self.home / ".config" / "Claude" / "scratch-workspaces" / "x" / "scratch-1"
        folder.mkdir(parents=True)
        self.assertTrue(is_scratch_folder(folder))
        with self.assertRaisesRegex(ValueError, "--scope user"):
            apply_profile(Profile(name="minimal", include=[]), cwd=folder, home=self.home)
        self.assertEqual(list(folder.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
