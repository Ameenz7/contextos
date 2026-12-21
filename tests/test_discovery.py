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
        install_path = self.home / ".claude/plugins/cache/market/demo-plugin/1.0.0"
        self.write(
            ".claude/plugins/installed_plugins.json",
            json.dumps(
                {
                    "version": 2,
                    "plugins": {
                        "demo-plugin@market": [{"scope": "user", "installPath": str(install_path)}]
                    },
                }
            ),
            base=self.home,
        )
        self.write("skills/plugin-skill/SKILL.md", "---\ndescription: plugin skill\n---\nBody", base=install_path)
        for internal in ("marketplaces", "data", "store", ".trash"):
            (self.home / ".claude/plugins" / internal).mkdir(parents=True)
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
        plugins = inventory.by_kind("plugin")
        self.assertEqual({c.name for c in plugins}, {"demo-plugin"})
        self.assertEqual(plugins[0].details["id"], "demo-plugin@market")
        self.assertEqual(plugins[0].path, str(install_path))
        self.assertIn("CLAUDE.md", {c.name for c in inventory.by_kind("instruction")})
        self.assertIn("MEMORY.md", {c.name for c in inventory.by_kind("knowledge")})
        serialized = json.dumps(inventory.to_dict())
        self.assertNotIn("supersecret", serialized)
        self.assertEqual(len(inventory.unmeasurable), 3)

    def test_project_plugin_directories_are_discovered(self):
        self.write(".claude/plugins/local-plugin/skills/local-skill/SKILL.md", "---\ndescription: x\n---\nBody")
        inventory = discover(home=self.home, cwd=self.cwd)
        self.assertEqual({c.name for c in inventory.by_kind("plugin")}, {"local-plugin"})
        self.assertIn("local-skill", {c.name for c in inventory.by_kind("skill")})

    def test_empty_environment(self):
        inventory = discover(home=self.home, cwd=self.cwd)
        self.assertEqual(inventory.capabilities, [])
        self.assertEqual(len(inventory.unmeasurable), 3)


if __name__ == "__main__":
    unittest.main()
