import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from contextos.launch import build_launch_plan
from contextos.pi_discovery import discover_pi
from contextos.pi_launch import materialize_pi_launch
from contextos.profiles import Profile

SKILL = "---\nname: demo\ndescription: demo skill\n---\nBody"


class PiLaunchTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        root = Path(self.tempdir.name).resolve()
        self.home = root / "home"
        self.cwd = root / "repo"
        self.agent = self.home / ".pi" / "agent"
        self.run_dir = root / "run"
        self.agent.mkdir(parents=True)
        (self.cwd / ".git").mkdir(parents=True)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("PI_CODING_AGENT_DIR", None)

    def write(self, path, content=""):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return str(path)

    def launch(self, include, exclude=(), command="pi"):
        profile = Profile(name="test", include=list(include), exclude=list(exclude))
        inventory = discover_pi(home=self.home, cwd=self.cwd)
        plan = build_launch_plan(profile, inventory, command)
        return materialize_pi_launch(plan, inventory, self.run_dir, home=self.home)

    def argv(self, *args, **kwargs):
        return self.launch(*args, **kwargs)[1]

    def values(self, argv, flag):
        return [value for name, value in zip(argv, argv[1:]) if name == flag]

    def test_full_profile_launches_pi_unchanged(self):
        self.write(self.cwd / ".pi/extensions/project.ts")
        self.assertEqual(self.argv(["*"], command="pi --verbose"), ["pi", "--verbose"])

    def test_loads_only_selected_resources(self):
        kept = self.write(self.agent / "skills/kept/SKILL.md", SKILL)
        self.write(self.agent / "skills/dropped/SKILL.md", SKILL)
        prompt = self.write(self.agent / "prompts/review.md")
        argv = self.argv(["skill:kept", "prompt:*"], command="pi --verbose")
        for flag in ("--no-extensions", "--no-skills", "--no-prompt-templates"):
            self.assertIn(flag, argv)
        self.assertEqual(self.values(argv, "--skill"), [kept])
        self.assertEqual(self.values(argv, "--prompt-template"), [prompt])
        self.assertEqual(argv[-1], "--verbose")

    def test_selecting_a_package_loads_its_resources(self):
        package = self.agent / "npm/node_modules/tools"
        extension = self.write(package / "extensions/web.ts")
        skill = self.write(package / "skills/one/SKILL.md", SKILL)
        self.write(self.agent / "settings.json", {"packages": ["npm:tools"]})
        argv = self.argv(["package:tools"])
        self.assertIn(extension, self.values(argv, "--extension"))
        self.assertEqual(self.values(argv, "--skill"), [skill])
        self.assertEqual(self.values(self.argv(["package:tools"], ["skill:one"]), "--skill"), [])

    def test_mcp_support_loads_only_when_a_server_is_selected(self):
        self.write(self.agent / "mcp.json", {"mcpServers": {"kept": {"command": "x"}, "other-one": {"command": "y"}}})
        self.assertNotIn("builtin:mcp", self.argv(["skill:*"]))
        argv = self.argv(["mcp_server:kept"])
        self.assertIn("builtin:mcp", argv)
        self.assertEqual(self.values(argv, "--exclude-tools"), ["mcp__other_one__*"])

    def test_instructions(self):
        user = self.write(self.agent / "AGENTS.md", "user")
        self.write(self.cwd / "CLAUDE.md", "project")
        self.assertNotIn("--no-context-files", self.argv(["instruction:*"]))
        self.assertIn("--no-context-files", self.argv(["skill:*"]))
        partial = self.argv(["instruction:AGENTS.md"])
        self.assertIn("--no-context-files", partial)
        self.assertEqual(self.values(partial, "--append-system-prompt"), [user])

    def test_untrusted_project_resources_are_refused(self):
        extension = self.write(self.cwd / ".pi/extensions/project.ts")
        trust_file = self.agent / "trust.json"
        with self.assertRaisesRegex(ValueError, "extension:project"):
            self.launch(["extension:*"])
        self.assertFalse(self.run_dir.exists())
        self.write(trust_file, {str(self.cwd.parent): True})
        self.assertIn(extension, self.argv(["extension:*"]))
        self.write(trust_file, {str(self.cwd.parent): True, str(self.cwd): False})
        with self.assertRaises(ValueError):
            self.launch(["extension:*"])

    def test_untrusted_project_packages_are_refused(self):
        self.write(self.cwd / ".pi/npm/node_modules/tools/extensions/web.ts")
        self.write(self.cwd / ".pi/settings.json", {"packages": ["npm:tools"]})
        with self.assertRaisesRegex(ValueError, "extension:web"):
            self.launch(["extension:web"])

    def test_manifest_and_environment_describe_the_launch(self):
        manifest, argv, environment = self.launch(["instruction:*"])
        data = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(data["target"], "pi")
        self.assertEqual(data["launch"]["argv"], argv)
        self.assertEqual(environment["CONTEXTOS_PROFILE"], "test")
        self.assertEqual(environment["CONTEXTOS_RUN_DIR"], str(self.run_dir))


if __name__ == "__main__":
    unittest.main()
