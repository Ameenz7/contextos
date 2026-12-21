import json
import tempfile
import unittest
from pathlib import Path

from contextos.discovery import discover


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        self.home = root / "home"
        self.cwd = root / "repo"
        self.home.mkdir()
        self.cwd.mkdir()

    def tearDown(self):
        self.tempdir.cleanup()

    def write(self, relative, content, base=None):
        path = (base or self.cwd) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_discovers_all_supported_capability_kinds(self):
        self.write(
            ".claude/skills/project-skill/SKILL.md",
            "---\ndescription: project skill\n---\nBody",
        )
        self.write(
            ".claude/skills/user-skill/SKILL.md",
            "---\ndescription: user skill\n---\nBody",
            base=self.home,
        )
        self.write(
            ".claude/plugins/demo-plugin/skills/plugin-skill/SKILL.md",
            "---\ndescription: plugin skill\n---\nBody",
            base=self.home,
        )
        settings = {
            "mcpServers": {
                "secret-server": {
                    "command": "server",
                    "args": ["--token", "supersecret"],
                }
            },
            "hooks": {"PreToolUse": []},
        }
        self.write(".claude/settings.json", json.dumps(settings))
        self.write("CLAUDE.md", "# Project instructions")
        self.write("MEMORY.md", "# Memory")

        inventory = discover(home=self.home, cwd=self.cwd)

        self.assertEqual(
            {capability.name for capability in inventory.by_kind("skill")},
            {"project-skill", "user-skill", "plugin-skill"},
        )
        self.assertIn("secret-server", {c.name for c in inventory.by_kind("mcp_server")})
        self.assertIn("PreToolUse", {c.name for c in inventory.by_kind("hook")})
        self.assertIn("demo-plugin", {c.name for c in inventory.by_kind("plugin")})
        self.assertIn("CLAUDE.md", {c.name for c in inventory.by_kind("instruction")})
        self.assertIn("MEMORY.md", {c.name for c in inventory.by_kind("knowledge")})
        serialized = json.dumps(inventory.to_dict())
        self.assertNotIn("supersecret", serialized)
        self.assertEqual(len(inventory.unmeasurable), 3)

    def test_empty_environment(self):
        inventory = discover(home=self.home, cwd=self.cwd)
        self.assertEqual(inventory.capabilities, [])
        self.assertEqual(len(inventory.unmeasurable), 3)


if __name__ == "__main__":
    unittest.main()
