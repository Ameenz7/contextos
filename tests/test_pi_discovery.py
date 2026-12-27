import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from contextos.cli import main
from contextos.measure import measure_inventory
from contextos.pi_discovery import discover_pi
from contextos.pi_resources import package_location

SKILL = "---\nname: demo\ndescription: demo skill\n---\nBody"


class PiDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        root = Path(self.tempdir.name).resolve()
        self.home = root / "home"
        self.cwd = root / "repo"
        self.agent = self.home / ".pi" / "agent"
        self.agent.mkdir(parents=True)
        (self.cwd / ".git").mkdir(parents=True)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("PI_CODING_AGENT_DIR", None)

    def write(self, path, content=""):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return path

    def names(self, kind):
        inventory = discover_pi(home=self.home, cwd=self.cwd)
        return sorted(capability.name for capability in inventory.by_kind(kind))

    def add_package(self, manifest=None, filters=None):
        package = self.agent / "npm/node_modules/@demo/tools"
        self.write(package / "package.json", {"pi": manifest} if manifest else {})
        self.write(package / "skills/one/SKILL.md", SKILL)
        self.write(package / "skills/two/SKILL.md", SKILL)
        self.write(package / "extensions/web.ts")
        source = "npm:@demo/tools@1.0.0"
        entry = source if filters is None else {"source": source, **filters}
        self.write(self.agent / "settings.json", {"packages": [entry]})

    def test_empty_setup_has_no_capabilities(self):
        self.assertEqual(discover_pi(home=self.home, cwd=self.cwd).capabilities, [])

    def test_discovers_user_project_and_shared_skills(self):
        self.write(self.agent / "skills/group/user-skill/SKILL.md", SKILL)
        self.write(self.agent / "skills/standalone.md", SKILL)
        self.write(self.cwd / ".pi/skills/project-skill/SKILL.md", SKILL)
        self.write(self.home / ".agents/skills/shared-skill/SKILL.md", SKILL)
        self.write(self.agent / "skills/.trash/old/SKILL.md", SKILL)
        self.write(self.agent / "skills/undescribed/SKILL.md", "---\nname: x\n---\n")
        self.assertEqual(self.names("skill"), ["project-skill", "shared-skill", "standalone", "user-skill"])

    def test_discovers_prompts_and_extensions(self):
        self.write(self.agent / "prompts/review.md")
        self.write(self.agent / "extensions/single.ts")
        self.write(self.agent / "extensions/folder/index.ts")
        self.write(self.agent / "extensions/folder/helper.ts")
        self.assertEqual(self.names("prompt"), ["review"])
        self.assertEqual(self.names("extension"), ["folder", "single"])

    def test_settings_add_paths_and_exclude_resources(self):
        self.write(self.home / "more/extra/SKILL.md", SKILL)
        self.write(self.agent / "skills/kept/SKILL.md", SKILL)
        self.write(self.agent / "skills/dropped/SKILL.md", SKILL)
        self.write(self.agent / "settings.json", {"skills": ["~/more", "-skills/dropped"]})
        self.assertEqual(self.names("skill"), ["extra", "kept"])

    def test_package_uses_conventional_directories(self):
        self.add_package()
        self.assertEqual(self.names("package"), ["@demo/tools"])
        self.assertEqual(self.names("skill"), ["one", "two"])
        self.assertEqual(self.names("extension"), ["web"])

    def test_package_manifest_limits_resources(self):
        self.add_package(manifest={"extensions": ["./extensions"]})
        self.assertEqual(self.names("skill"), [])
        self.assertEqual(self.names("extension"), ["web"])

    def test_filtered_package_falls_back_to_directories_its_manifest_omits(self):
        self.add_package(manifest={"extensions": ["./extensions"]}, filters={"extensions": []})
        self.assertEqual(self.names("skill"), ["one", "two"])
        self.assertEqual(self.names("extension"), [])

    def test_mcp_servers_are_hidden_when_mcp_is_off(self):
        self.write(self.agent / "mcp.json", {"mcpServers": {"demo": {"command": "x"}}})
        self.write(self.agent / "settings.json", {"extensions": ["-builtin:mcp"]})
        self.assertEqual(self.names("mcp_server"), [])
        self.write(self.cwd / ".pi/settings.json", {"extensions": ["+builtin:mcp"]})
        self.assertEqual(self.names("mcp_server"), ["demo"])

    def test_package_index_extension_is_named_after_its_package(self):
        self.add_package(manifest={"extensions": ["./dist"]})
        self.write(self.agent / "npm/node_modules/@demo/tools/dist/index.js")
        self.assertEqual(self.names("extension"), ["@demo/tools"])

    def test_symlink_loops_are_skipped(self):
        self.write(self.agent / "skills/kept/SKILL.md", SKILL)
        (self.agent / "skills/loop").symlink_to(self.agent / "skills")
        (self.agent / "skills/self").symlink_to(self.agent / "skills/self")
        self.assertEqual(self.names("skill"), ["kept"])

    def test_package_filters(self):
        cases = (
            ([], []),
            (["skills/one"], ["one"]),
            (["!skills/one"], ["two"]),
            (["!skills/*", "+skills/two"], ["two"]),
            (["-skills/two"], ["one"]),
        )
        for patterns, expected in cases:
            with self.subTest(patterns=patterns):
                self.add_package(filters={"skills": patterns})
                self.assertEqual(self.names("skill"), expected)

    def test_project_package_replaces_user_package(self):
        self.add_package()
        self.write(
            self.cwd / ".pi/npm/node_modules/@demo/tools/skills/project-only/SKILL.md",
            SKILL,
        )
        self.write(self.cwd / ".pi/settings.json", {"packages": ["npm:@demo/tools"]})
        self.assertEqual(self.names("package"), ["@demo/tools"])
        self.assertEqual(self.names("skill"), ["project-only"])

    def test_mcp_servers_respect_project_overrides_and_hide_config(self):
        servers = {"kept": {"command": "x", "args": ["supersecret"]}, "off": {"command": "y"}}
        self.write(self.agent / "mcp.json", {"mcpServers": servers})
        self.write(self.cwd / ".pi/mcp.json", {"mcpServers": {"off": {"enabled": False}}})
        self.assertEqual(self.names("mcp_server"), ["kept"])
        output = json.dumps(discover_pi(home=self.home, cwd=self.cwd).to_dict())
        self.assertNotIn("supersecret", output)

    def test_instructions_use_first_context_file_per_directory(self):
        self.write(self.agent / "AGENTS.md", "user")
        self.write(self.cwd / "AGENTS.md", "project")
        self.write(self.cwd / "CLAUDE.md", "ignored")
        self.write(self.cwd.parent / "CLAUDE.md", "parent")
        self.write(self.cwd / ".pi/SYSTEM.md", "system")
        self.write(self.agent / "SYSTEM.md", "overridden")
        inventory = discover_pi(home=self.home, cwd=self.cwd)
        paths = {capability.path for capability in inventory.by_kind("instruction")}
        expected = (
            self.agent / "AGENTS.md",
            self.cwd / "AGENTS.md",
            self.cwd.parent / "CLAUDE.md",
            self.cwd / ".pi/SYSTEM.md",
        )
        self.assertTrue({str(path) for path in expected} <= paths)
        self.assertNotIn(str(self.cwd / "CLAUDE.md"), paths)
        self.assertNotIn(str(self.agent / "SYSTEM.md"), paths)

    def test_command_only_skills_add_no_prompt_metadata(self):
        self.write(
            self.agent / "skills/manual/SKILL.md",
            "---\ndescription: manual\ndisable-model-invocation: true\n---\n",
        )
        result = measure_inventory(discover_pi(home=self.home, cwd=self.cwd))
        self.assertEqual(result["measured"]["counts"]["skill"], 1)
        self.assertEqual(result["estimates"]["active_skill_metadata_chars"], 0)

    def test_agent_directory_can_be_overridden(self):
        custom = self.home / "custom"
        self.write(custom / "skills/custom-skill/SKILL.md", SKILL)
        os.environ["PI_CODING_AGENT_DIR"] = str(custom)
        self.assertEqual(self.names("skill"), ["custom-skill"])

    def test_package_locations(self):
        base = self.agent
        cases = {
            "npm:tools": ("tools", base / "npm/node_modules/tools"),
            "npm:@demo/tools@1.2.3": ("@demo/tools", base / "npm/node_modules/@demo/tools"),
            "git:github.com/demo/tools@v1": ("tools", base / "git/github.com/demo/tools"),
            "git:git@github.com:demo/tools.git": ("tools", base / "git/github.com/demo/tools"),
            "https://github.com/demo/tools": ("tools", base / "git/github.com/demo/tools"),
            "./local": ("local", base / "local"),
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                self.assertEqual(package_location(source, base, self.home), expected)

    def test_cli_target_selects_pi(self):
        self.write(self.agent / "skills/pi-skill/SKILL.md", SKILL)
        for target, expected in (("pi", ["pi-skill"]), ("claude", [])):
            output = io.StringIO()
            with patch("pathlib.Path.home", return_value=self.home), redirect_stdout(output):
                self.assertEqual(main(["inventory", "--target", target, "--json"]), 0)
            capabilities = json.loads(output.getvalue())["capabilities"]
            skills = [item["name"] for item in capabilities if item["kind"] == "skill" and item["scope"] == "user"]
            self.assertEqual(skills, expected)


if __name__ == "__main__":
    unittest.main()
