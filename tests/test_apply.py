import io
import json
import os
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from contextos.apply import (
    _merge,
    _unmerge,
    apply_profile,
    find_claude,
    live_capabilities,
    parse_context_items,
    plan_settings,
    read_state,
    reset_profile,
)
from contextos.cli import main
from contextos.models import Inventory
from contextos.profiles import Profile

REPORT = """## Context Usage

**Tokens:** {total} / 1m (2%)

### Estimated usage by category

| Category | Tokens | Percentage |
|----------|--------|------------|
| System prompt | 2.8k | 0.3% |
| Skills | {skills} | 0.8% |
| Free space | 943.8k | 94.4% |

### MCP Tools

| Tool | Server | Tokens |
|------|--------|--------|
| mcp__github__search | github | 200 |
| mcp__github__issue | github | 150 |
| mcp__claude_ai_Gmail__send | claude_ai_Gmail | 300 |

### Skills

| Skill | Source | Tokens |
|-------|--------|--------|
| my-skill | User | ~200 |
| dataviz | Built-in | ~480 |
| docs | claude.ai sync | ~340 |
| superpowers:brainstorming | claude.ai sync | ~80 |
| ponytail:ponytail | Plugin (ponytail) | ~130 |
| contextos:context | Plugin (contextos) | ~60 |
"""
TOOLS = ["Artifact", "ArtifactComments", "ArtifactData", "ReportFindings", "ScheduleWakeup"]
FULL = REPORT.format(total="20k", skills="1.3k")
LEAN = REPORT.format(total="9k", skills="0")

PLUGINS = [
    {"id": "ponytail@ponytail", "enabled": True, "scope": "user"},
    {"id": "superpowers@synced", "enabled": True, "scope": "synced"},
    {"id": "old@market", "enabled": False, "scope": "user"},
    {"id": "contextos@contextos", "enabled": True, "scope": "user"},
    {"id": "cc-plugin-privacy@builtin", "enabled": True, "scope": "user"},
]

FAKE_CLAUDE = """#!{python}
import json, os, sys
args = sys.argv[1:]
if args[:2] == ["plugin", "list"]:
    print(json.dumps({plugins!r}))
    raise SystemExit(0)
settings = os.path.join(os.getcwd(), ".claude", "settings.local.json")
lean = os.path.exists(settings) and "disableClaudeAiConnectors" in open(settings).read()
print({lean!r} if lean else {full!r})
"""


def capabilities():
    return live_capabilities(FULL, PLUGINS, Inventory())


class ParseAndPlanTests(unittest.TestCase):
    def test_parse_context_items(self):
        items = parse_context_items(FULL)
        self.assertEqual(items["mcp_servers"], ["github", "claude_ai_Gmail"])
        self.assertIn({"name": "dataviz", "source": "Built-in"}, items["skills"])
        self.assertEqual(len(items["skills"]), 6)

    def test_live_capabilities_skip_builtin_plugins_contextos_and_plugin_skills(self):
        names = {(c.kind, c.name) for c in capabilities()}
        self.assertIn(("plugin", "ponytail"), names)
        self.assertIn(("plugin", "superpowers"), names)
        self.assertNotIn(("plugin", "old"), names)
        self.assertNotIn(("plugin", "contextos"), names)
        self.assertNotIn(("plugin", "cc-plugin-privacy"), names)
        self.assertIn(("bundled", "dataviz"), names)
        self.assertIn(("skill", "docs"), names)
        self.assertNotIn(("skill", "superpowers:brainstorming"), names)
        self.assertIn(("mcp_server", "github"), names)
        self.assertNotIn(("mcp_server", "claude_ai_Gmail"), names)
        self.assertIn(("connector", "claude.ai"), names)

    def test_minimal_turns_everything_off(self):
        changes = plan_settings(Profile(name="minimal", include=["instruction:*", "knowledge:*"]), capabilities())
        self.assertEqual(changes["enabledPlugins"], {"ponytail@ponytail": False, "superpowers@synced": False, "superpowers@inline": False})
        self.assertEqual(changes["skillOverrides"], {"my-skill": "off", "dataviz": "off", "docs": "off"})
        self.assertEqual(changes["deniedMcpServers"], [{"serverName": "github"}])
        self.assertTrue(changes["disableClaudeAiConnectors"])

    def test_selected_items_stay_on(self):
        profile = Profile(
            name="coding",
            include=["plugin:superpowers", "skill:my-*", "bundled:*", "mcp_server:github", "connector:*"],
        )
        changes = plan_settings(profile, capabilities())
        self.assertEqual(changes["enabledPlugins"], {"ponytail@ponytail": False})
        self.assertEqual(changes["skillOverrides"], {"docs": "off"})
        self.assertNotIn("deniedMcpServers", changes)
        self.assertNotIn("disableClaudeAiConnectors", changes)

    def test_merge_and_unmerge_restore_exactly(self):
        original = {
            "permissions": {"allow": ["Bash(ls)"]},
            "enabledPlugins": {"ponytail@ponytail": True, "x@y": True},
            "deniedMcpServers": [{"serverName": "github"}],
            "disableClaudeAiConnectors": False,
        }
        original["permissions"]["deny"] = ["mcp__github", "Read(.env)"]
        settings = json.loads(json.dumps(original))
        changes = plan_settings(Profile(name="minimal", include=["instruction:*"]), capabilities())
        undo = _merge(settings, changes)
        self.assertFalse(settings["enabledPlugins"]["ponytail@ponytail"])
        self.assertTrue(settings["disableClaudeAiConnectors"])
        self.assertEqual(settings["deniedMcpServers"], [{"serverName": "github"}])
        undo = json.loads(json.dumps(undo))
        _unmerge(settings, undo)
        self.assertEqual(settings, original)

    def test_unmerge_removes_keys_that_did_not_exist(self):
        settings = {}
        undo = _merge(settings, plan_settings(Profile(name="minimal", include=[]), capabilities()))
        _unmerge(settings, undo)
        self.assertEqual(settings, {})


class ApplyTestCase(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("XDG_CONFIG_HOME", None)
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        self.home = root / "home"
        self.cwd = root / "repo"
        self.bin = root / "bin"
        for path in (self.home, self.cwd, self.bin):
            path.mkdir()
        fake = self.bin / "claude"
        fake.write_text(
            FAKE_CLAUDE.format(python=sys.executable, plugins=PLUGINS, full=FULL, lean=LEAN),
            encoding="utf-8",
        )
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.settings = self.cwd / ".claude" / "settings.local.json"
        self.old_cwd = os.getcwd()
        os.chdir(self.cwd)
        self.path = f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}"

    def tearDown(self):
        os.chdir(self.old_cwd)
        self.tempdir.cleanup()

    def run_cli(self, args):
        output = io.StringIO()
        with patch("pathlib.Path.home", return_value=self.home), patch.dict(os.environ, {"PATH": self.path}), redirect_stdout(output):
            code = main(args)
        return code, output.getvalue()


class ApplyCommandTests(ApplyTestCase):
    def test_apply_writes_settings_measures_and_reset_restores(self):
        self.settings.parent.mkdir()
        original = {"permissions": {"allow": ["Bash(ls)"]}, "skillOverrides": {"docs": "on"}}
        self.settings.write_text(json.dumps(original), encoding="utf-8")

        code, output = self.run_cli(["apply", "minimal"])
        self.assertEqual(code, 0)
        self.assertIn("Session start, measured in the terminal: 20,000 -> 9,000 tokens (11,000 saved)", output)
        self.assertIn("claude.ai connectors off", output)
        settings = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(settings["skillOverrides"]["docs"], "off")
        self.assertFalse(settings["enabledPlugins"]["superpowers@synced"])
        self.assertNotIn("contextos@contextos", settings["enabledPlugins"])
        self.assertEqual(settings["permissions"], {"allow": ["Bash(ls)"], "deny": ["mcp__github", *TOOLS]})
        self.assertEqual(read_state("project", self.cwd, self.home)["profile"], "minimal")

        code, output = self.run_cli(["reset"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8")), original)
        self.assertIsNone(read_state("project", self.cwd, self.home))

    def test_reapply_starts_from_original_settings(self):
        self.run_cli(["apply", "minimal", "--no-measure"])
        profile = self.cwd / ".contextos" / "profiles" / "keep-docs.json"
        profile.parent.mkdir(parents=True)
        profile.write_text(json.dumps({"name": "keep-docs", "include": ["skill:docs"]}), encoding="utf-8")
        self.run_cli(["apply", "keep-docs", "--no-measure"])
        settings = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertNotIn("docs", settings["skillOverrides"])
        self.run_cli(["reset"])
        self.assertFalse(self.settings.exists())

    def test_reapply_remembers_blocked_desktop_servers(self):
        self.run_cli(["apply", "minimal", "--no-measure"])
        path = self.cwd / ".contextos" / "applied.json"
        state = json.loads(path.read_text(encoding="utf-8"))
        state["off"].append({"selector": "desktop:ccd_view", "source": "Claude Desktop", "tokens": 5, "tools": ["x"]})
        path.write_text(json.dumps(state), encoding="utf-8")
        for _ in range(2):
            self.run_cli(["apply", "minimal", "--no-measure"])
            deny = json.loads(self.settings.read_text(encoding="utf-8"))["permissions"]["deny"]
            self.assertIn("mcp__ccd_view", deny)

    def test_dry_run_does_not_write(self):
        code, output = self.run_cli(["apply", "minimal", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("Would apply profile minimal", output)
        self.assertFalse(self.settings.exists())

    def test_full_profile_only_resets(self):
        self.run_cli(["apply", "minimal", "--no-measure"])
        code, output = self.run_cli(["apply", "full"])
        self.assertEqual(code, 0)
        self.assertIn("loads everything", output)
        self.assertFalse(self.settings.exists())

    def test_user_scope_writes_user_settings(self):
        code, _ = self.run_cli(["apply", "minimal", "--scope", "user", "--no-measure"])
        self.assertEqual(code, 0)
        user_settings = self.home / ".claude" / "settings.json"
        self.assertTrue(json.loads(user_settings.read_text(encoding="utf-8"))["disableClaudeAiConnectors"])
        self.assertFalse(self.settings.exists())
        _, status = self.run_cli(["status"])
        self.assertIn("user: minimal", status)
        self.run_cli(["reset", "--scope", "user"])
        self.assertFalse(user_settings.exists())

    def test_invalid_settings_are_left_untouched(self):
        self.settings.parent.mkdir()
        self.settings.write_text("{not json", encoding="utf-8")
        code, _ = self.run_cli(["apply", "minimal"])
        self.assertEqual(code, 2)
        self.assertEqual(self.settings.read_text(encoding="utf-8"), "{not json")

    def test_reset_without_apply(self):
        code, output = self.run_cli(["reset"])
        self.assertEqual(code, 0)
        self.assertIn("No profile is applied", output)


class FindClaudeTests(unittest.TestCase):
    def test_uses_execpath_when_not_on_path(self):
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / "claude-binary"
            executable.write_text("#!/bin/sh\n", encoding="utf-8")
            executable.chmod(0o755)
            with patch.dict(os.environ, {"PATH": directory + "/nothing", "CLAUDE_CODE_EXECPATH": str(executable)}), patch(
                "pathlib.Path.home", return_value=Path(directory)
            ):
                self.assertEqual(find_claude(), str(executable))


if __name__ == "__main__":
    unittest.main()
