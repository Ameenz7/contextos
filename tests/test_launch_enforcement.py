import json
import tempfile
import unittest
from pathlib import Path

from contextos.discovery import discover
from contextos.launch import build_launch_plan, materialize_launch_plan
from contextos.profiles import Profile


class LaunchEnforcementTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        self.home = root / "home"
        self.cwd = root / "repo"
        self.home.mkdir()
        self.cwd.mkdir()
        self.write(".claude/skills/user-skill/SKILL.md", "---\ndescription: user\n---\nUser", base=self.home)
        self.write(".claude/skills/project-skill/SKILL.md", "---\ndescription: project\n---\nProject")
        self.write(".claude/commands/user-command.md", "---\ndescription: command\n---\nRun")
        self.write(".claude/agents/project-agent.md", "---\ndescription: agent\n---\nAgent")
        self.write(
            ".claude/settings.json",
            json.dumps(
                {
                    "mcpServers": {
                        "project-server": {
                            "type": "http",
                            "url": "https://example.com/mcp",
                        }
                    },
                    "hooks": {
                        "PreToolUse": [
                            {
                                "matcher": "Bash",
                                "hooks": [{"type": "command", "command": "echo hook"}],
                            }
                        ]
                    },
                }
            ),
        )
        self.write(
            ".claude.json",
            json.dumps(
                {
                    "mcpServers": {
                        "user-server": {
                            "command": "node",
                            "args": ["user-server.js"],
                        }
                    }
                }
            ),
            base=self.home,
        )
        self.write("CLAUDE.md", "# Project instructions")
        self.write("MEMORY.md", "# Memory")
        self.plugin_dir = self.home / ".claude" / "plugins" / "cache" / "marketplace" / "demo-plugin" / "1.0.0"
        self.write(
            ".claude/plugins/installed_plugins.json",
            json.dumps(
                {
                    "version": 2,
                    "plugins": {
                        "demo-plugin@marketplace": [{"scope": "user", "installPath": str(self.plugin_dir)}]
                    },
                }
            ),
            base=self.home,
        )
        self.write("skills/plugin-skill/SKILL.md", "---\ndescription: plugin\n---\nPlugin", base=self.plugin_dir)
        self.inventory = discover(home=self.home, cwd=self.cwd)
        self.plugin_entries = [
            {"id": "demo-plugin@marketplace", "enabled": True},
            {"id": "other-plugin@marketplace", "enabled": True},
            {"id": "cc-plugin-privacy@builtin", "enabled": True},
        ]

    def tearDown(self):
        self.tempdir.cleanup()

    def write(self, relative, content, base=None):
        path = (base or self.cwd) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_isolated_launch_enforces_selected_capabilities(self):
        profile = Profile(
            name="isolated",
            include=[
                "skill:project-skill",
                "command:user-command",
                "agent:project-agent",
                "hook:PreToolUse",
                "mcp_server:project-server",
                "instruction:CLAUDE.md",
                "knowledge:MEMORY.md",
            ],
        )
        plan = build_launch_plan(profile, self.inventory, "claude {manifest}")
        run_dir = Path(self.tempdir.name) / "isolated-run"
        manifest, argv, env = materialize_launch_plan(
            plan,
            run_dir,
            plugin_entries=self.plugin_entries,
        )

        self.assertIn("--setting-sources", argv)
        self.assertEqual(argv[argv.index("--setting-sources") + 1], "")
        self.assertIn("--strict-mcp-config", argv)
        mcp_config = json.loads(Path(argv[argv.index("--mcp-config") + 1]).read_text(encoding="utf-8"))
        self.assertEqual(set(mcp_config["mcpServers"]), {"project-server"})
        settings_path = Path(argv[argv.index("--settings") + 1])
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        self.assertFalse(settings["autoMemoryEnabled"])
        self.assertTrue(settings["disableBundledSkills"])
        self.assertEqual(
            settings["enabledPlugins"],
            {
                "demo-plugin@marketplace": False,
                "other-plugin@marketplace": False,
            },
        )

        session_plugin = Path(argv[argv.index("--plugin-dir") + 1])
        session_manifest = json.loads(
            (session_plugin / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        self.assertEqual(session_manifest["name"], "contextos-session-isolated")
        self.assertTrue((session_plugin / "skills" / "project-skill" / "SKILL.md").is_file())
        self.assertFalse((session_plugin / "skills" / "user-skill").exists())
        self.assertTrue((session_plugin / "commands" / "user-command.md").is_file())
        self.assertTrue((session_plugin / "agents" / "project-agent.md").is_file())
        hooks = json.loads((session_plugin / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        self.assertIn("PreToolUse", hooks["hooks"])

        mcp_path = Path(argv[argv.index("--mcp-config") + 1])
        mcp_config = json.loads(mcp_path.read_text(encoding="utf-8"))
        self.assertEqual(list(mcp_config["mcpServers"]), ["project-server"])

        prompt_path = Path(argv[argv.index("--append-system-prompt-file") + 1])
        prompt = prompt_path.read_text(encoding="utf-8")
        self.assertIn("# Project instructions", prompt)
        self.assertIn("# Memory", prompt)
        self.assertEqual(env["CONTEXTOS_SETTINGS"], str(settings_path))
        self.assertEqual(env["CONTEXTOS_SESSION_PLUGIN"], str(session_plugin))
        self.assertEqual(env["CONTEXTOS_MCP_CONFIG"], str(mcp_path))
        self.assertEqual(env["CONTEXTOS_PROMPT_FILE"], str(prompt_path))
        self.assertTrue(manifest.is_file())

    def test_unrestricted_profile_launches_normally(self):
        profile = Profile(name="full", include=["*"])
        plan = build_launch_plan(profile, self.inventory, "claude {manifest}")
        run_dir = Path(self.tempdir.name) / "full-run"
        _, argv, _ = materialize_launch_plan(plan, run_dir, plugin_entries=[])
        self.assertNotIn("--setting-sources", argv)
        self.assertNotIn("--settings", argv)
        self.assertNotIn("--plugin-dir", argv)
        self.assertNotIn("--strict-mcp-config", argv)
        self.assertFalse((run_dir / "settings.json").exists())

    def test_execute_requires_plugin_introspection(self):
        profile = Profile(name="minimal", include=["instruction:*"])
        plan = build_launch_plan(
            profile,
            self.inventory,
            "definitely-not-a-real-command {manifest}",
        )
        with self.assertRaises(ValueError):
            materialize_launch_plan(
                plan,
                Path(self.tempdir.name) / "missing-run",
                require_enforcement=True,
            )

    def test_selected_plugin_is_loaded_and_others_disabled(self):
        profile = Profile(name="with-plugin", include=["plugin:demo-plugin", "instruction:*"])
        plan = build_launch_plan(profile, self.inventory, "claude {manifest}")
        run_dir = Path(self.tempdir.name) / "plugin-run"
        _, argv, _ = materialize_launch_plan(
            plan,
            run_dir,
            plugin_entries=self.plugin_entries,
        )
        settings_path = Path(argv[argv.index("--settings") + 1])
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        self.assertTrue(settings["enabledPlugins"]["demo-plugin@marketplace"])
        self.assertFalse(settings["enabledPlugins"]["other-plugin@marketplace"])
        plugin_dirs = [argv[index + 1] for index, arg in enumerate(argv) if arg == "--plugin-dir"]
        self.assertIn(str(self.plugin_dir), plugin_dirs)

    def test_profile_without_mcp_servers_still_blocks_mcp(self):
        profile = Profile(name="no-mcp", include=["instruction:*"])
        plan = build_launch_plan(profile, self.inventory, "claude")
        _, argv, _ = materialize_launch_plan(plan, Path(self.tempdir.name) / "no-mcp-run", plugin_entries=[])
        self.assertIn("--strict-mcp-config", argv)
        self.assertNotIn("--mcp-config", argv)

    def test_bundled_skills_can_be_allowed(self):
        profile = Profile(name="with-bundled", include=["bundled:*", "instruction:*"])
        plan = build_launch_plan(profile, self.inventory, "claude {manifest}")
        run_dir = Path(self.tempdir.name) / "bundled-run"
        _, argv, _ = materialize_launch_plan(plan, run_dir, plugin_entries=[])
        settings_path = Path(argv[argv.index("--settings") + 1])
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        self.assertNotIn("disableBundledSkills", settings)


if __name__ == "__main__":
    unittest.main()
