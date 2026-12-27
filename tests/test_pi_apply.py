import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from contextos.cli import main
from contextos.pi_apply import apply_pi_profile, pi_state_path, reset_pi_profile
from contextos.pi_discovery import discover_pi
from contextos.profiles import Profile

SKILL = "---\nname: demo\ndescription: demo skill\n---\nBody"
MINIMAL = Profile(name="minimal", include=["instruction:*"])


class PiApplyTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        root = Path(self.tempdir.name).resolve()
        self.home = root / "home"
        self.cwd = root / "repo"
        self.agent = self.home / ".pi" / "agent"
        self.settings = self.agent / "settings.json"
        self.mcp = self.agent / "mcp.json"
        self.agent.mkdir(parents=True)
        (self.cwd / ".git").mkdir(parents=True)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        for name in ("PI_CODING_AGENT_DIR", "XDG_CONFIG_HOME"):
            os.environ.pop(name, None)
        self.build_setup()

    def build_setup(self):
        package = self.agent / "npm/node_modules/tools"
        self.write(package / "package.json", {"pi": {"extensions": ["./extensions"], "skills": ["./skills"]}})
        self.write(package / "extensions/web.ts")
        self.write(package / "skills/one/SKILL.md", SKILL)
        self.write(package / "skills/two/SKILL.md", SKILL)
        self.write(package / "prompts/undeclared.md")
        self.write(self.agent / "skills/mine/SKILL.md", SKILL)
        self.write(self.home / ".agents/skills/shared/SKILL.md", SKILL)
        self.write(self.settings, {"theme": "dark", "packages": ["npm:tools"]})
        self.write(self.mcp, {"mcpServers": {"a": {"command": "x"}, "b": {"command": "y", "enabled": True}}})

    def write(self, path, content=""):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")

    def read(self, path):
        return json.loads(path.read_text(encoding="utf-8"))

    def config(self):
        return self.read(self.settings), self.read(self.mcp)

    def apply(self, *include, **options):
        profile = Profile(name="test", include=list(include)) if include else MINIMAL
        return apply_pi_profile(profile, home=self.home, measure=False, **options)

    def loaded(self):
        inventory = discover_pi(home=self.home, cwd=self.cwd)
        return {f"{item.kind}:{item.name}" for item in inventory.capabilities if item.kind != "package"}

    def test_minimal_turns_everything_off_and_reset_restores_it(self):
        original = self.config()
        result = self.apply()
        self.assertEqual(self.loaded(), set())
        self.assertIn("package:tools", result["off"])
        self.assertEqual(self.read(self.settings)["theme"], "dark")
        reset_pi_profile(self.home)
        self.assertEqual(self.config(), original)
        self.assertFalse(pi_state_path(self.home).exists())
        self.assertIsNone(reset_pi_profile(self.home))

    def test_keeps_selected_parts_of_a_package(self):
        self.apply("skill:one", "skill:shared")
        self.assertEqual(self.loaded(), {"skill:one", "skill:shared"})

    def test_keeps_a_whole_package_unchanged(self):
        self.apply("package:tools")
        self.assertEqual(self.read(self.settings)["packages"], ["npm:tools"])
        self.assertEqual(self.loaded(), {"extension:web", "skill:one", "skill:two"})

    def test_keeps_selected_mcp_servers(self):
        original = self.config()
        self.apply("mcp_server:a")
        self.assertEqual(self.loaded(), {"mcp_server:a"})
        reset_pi_profile(self.home)
        self.assertEqual(self.config(), original)

    def test_contextos_itself_stays_on(self):
        installs = {
            "git:github.com/Ameenz7/contextos": "git/github.com/Ameenz7/contextos",
            "npm:pi-contextos": "npm/node_modules/pi-contextos",
        }
        for source, location in installs.items():
            with self.subTest(source=source):
                self.write(self.agent / location / "extensions/contextos.ts")
                self.write(self.settings, {"packages": [source, "npm:tools"]})
                self.assertIn("package:tools", self.apply()["off"])
                self.assertEqual(self.loaded(), {"extension:contextos"})
                reset_pi_profile(self.home)

    def test_existing_filters_are_extended_and_restored(self):
        self.write(self.settings, {"packages": [{"source": "npm:tools", "skills": ["!skills/two"]}], "skills": ["-skills/x"]})
        original = self.config()
        self.apply("extension:web")
        self.assertEqual(self.loaded(), {"extension:web"})
        reset_pi_profile(self.home)
        self.assertEqual(self.config(), original)

    def test_applying_another_profile_starts_from_the_original_settings(self):
        original = self.config()
        self.apply()
        self.apply("skill:mine")
        self.assertEqual(self.loaded(), {"skill:mine"})
        self.apply("*")
        self.assertEqual(self.config(), original)

    def test_reset_keeps_changes_made_after_apply(self):
        self.apply()
        settings = self.read(self.settings)
        settings["theme"] = "light"
        settings["packages"][0]["source"] = "npm:tools@2.0.0"
        settings["packages"].append("npm:added-later")
        self.write(self.settings, settings)
        reset_pi_profile(self.home)
        expected = {"theme": "light", "packages": ["npm:tools@2.0.0", "npm:added-later"]}
        self.assertEqual(self.read(self.settings), expected)

    def test_dry_run_writes_nothing(self):
        original = self.config()
        self.assertTrue(self.apply(dry_run=True)["off"])
        self.assertEqual(self.config(), original)
        self.assertFalse(pi_state_path(self.home).exists())

    def test_invalid_settings_are_left_alone(self):
        self.write(self.settings, "{broken")
        with self.assertRaisesRegex(ValueError, "not valid JSON"):
            self.apply()
        self.assertEqual(self.settings.read_text(encoding="utf-8"), "{broken")

    def test_file_permissions_and_symlinks_are_kept(self):
        self.mcp.chmod(0o600)
        target = self.home / "dotfiles/settings.json"
        target.parent.mkdir()
        self.settings.rename(target)
        self.settings.symlink_to(target)
        self.apply("mcp_server:a")
        self.assertEqual(self.mcp.stat().st_mode & 0o777, 0o600)
        self.assertTrue(self.settings.is_symlink())
        self.assertEqual(self.read(target)["theme"], "dark")

    def test_refuses_to_mix_agent_directories(self):
        self.apply()
        os.environ["PI_CODING_AGENT_DIR"] = str(self.home / "other")
        with self.assertRaisesRegex(ValueError, "reset it first"):
            self.apply()

    def test_failed_measurement_still_applies(self):
        with patch("contextos.pi_apply.run_pi_probe", side_effect=ValueError("not logged in")):
            result = apply_pi_profile(MINIMAL, home=self.home)
        self.assertEqual(result["after"], {"error": "not logged in"})
        self.assertEqual(self.loaded(), set())

    def run_cli(self, *args):
        output = io.StringIO()
        with patch("pathlib.Path.home", return_value=self.home), redirect_stdout(output), redirect_stderr(output):
            code = main(list(args))
        return code, output.getvalue()

    def test_cli(self):
        code, output = self.run_cli("apply", "minimal", "--target", "pi", "--no-measure")
        self.assertEqual(code, 0, output)
        self.assertIn("package:tools", output)
        self.assertIn("pi: minimal", self.run_cli("status")[1])
        self.assertIn("Removed profile minimal", self.run_cli("reset", "--target", "pi")[1])
        self.assertIn("No profile is applied to pi", self.run_cli("reset", "--target", "pi")[1])
        self.assertEqual(self.run_cli("apply", "minimal", "--target", "pi", "--scope", "project")[0], 2)


if __name__ == "__main__":
    unittest.main()
