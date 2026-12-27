import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from contextos import __version__


class PluginTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1]

    def test_manifest_and_components_exist(self):
        manifest = json.loads(
            (self.root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["name"], "contextos")
        self.assertEqual(manifest["version"], __version__)
        self.assertTrue(manifest["description"])
        self.assertTrue(manifest["author"]["name"])
        self.assertEqual(manifest["license"], "MIT")
        self.assertTrue((self.root / "LICENSE").is_file())
        self.assertTrue((self.root / manifest["icon"]).is_file())
        marketplace = json.loads(
            (self.root / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8")
        )
        self.assertEqual(marketplace["name"], "contextos")
        self.assertEqual(marketplace["owner"]["name"], "Ameenz7")
        self.assertEqual(marketplace["plugins"][0]["author"]["name"], manifest["author"]["name"])
        self.assertEqual(
            marketplace["plugins"][0]["source"]["repo"],
            "Ameenz7/contextos",
        )
        for relative in (
            "skills/context/SKILL.md",
            "commands/inventory.md",
            "commands/measure.md",
            "commands/bench.md",
            "commands/apply.md",
            "commands/reset.md",
            "commands/favorites.md",
            "commands/launch.md",
            "agents/context-auditor.md",
            "hooks/hooks.json",
            "bin/contextos",
        ):
            self.assertTrue((self.root / relative).is_file(), relative)
        self.assertTrue(os.access(self.root / "bin" / "contextos", os.X_OK))

    def test_pi_package_exposes_only_the_command_extension(self):
        package = json.loads((self.root / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(package["version"], __version__)
        self.assertEqual(list(package["pi"]), ["extensions"])
        for relative in package["pi"]["extensions"]:
            self.assertTrue((self.root / relative).is_file(), relative)

    def test_hooks_reference_plugin_executable(self):
        hooks = json.loads(
            (self.root / "hooks" / "hooks.json").read_text(encoding="utf-8")
        )
        session = hooks["hooks"]["SessionStart"][0]
        self.assertEqual(session["matcher"], "startup|resume|clear|fork")
        command = session["hooks"][0]["command"]
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/bin/contextos", command)
        self.assertTrue(command.endswith(" session"))

    def test_skill_and_agent_frontmatter(self):
        skill = (self.root / "skills" / "context" / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill.startswith("---\n"))
        self.assertIn("name: context", skill)
        self.assertIn("description:", skill)
        agent = (self.root / "agents" / "context-auditor.md").read_text(encoding="utf-8")
        self.assertTrue(agent.startswith("---\n"))
        self.assertIn("name: context-auditor", agent)
        self.assertIn("description:", agent)

    def test_executable_version(self):
        result = subprocess.run(
            [str(self.root / "bin" / "contextos"), "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), __version__)

    def test_session_hook_end_to_end(self):
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            home = root / "home"
            cwd = root / "repo"
            home.mkdir()
            cwd.mkdir()
            (cwd / "CLAUDE.md").write_text("# Instructions", encoding="utf-8")
            env = os.environ.copy()
            env["HOME"] = str(home)
            result = subprocess.run(
                [str(self.root / "bin" / "contextos"), "session"],
                input="{}",
                capture_output=True,
                text=True,
                cwd=cwd,
                env=env,
                check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ContextOS inventory:", result.stdout)
        self.assertIn("instructions=1", result.stdout)
        self.assertIn("CLAUDE.md", result.stdout)


    def test_versions_match(self):
        import re

        from contextos import __version__

        manifest = json.loads((self.root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        pyproject = (self.root / "pyproject.toml").read_text(encoding="utf-8")
        self.assertEqual(manifest["version"], __version__)
        self.assertRegex(pyproject, rf'(?m)^version = "{re.escape(__version__)}"$')


if __name__ == "__main__":
    unittest.main()
