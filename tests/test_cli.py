import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from contextos.cli import main


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        self.home = root / "home"
        self.cwd = root / "repo"
        self.home.mkdir()
        self.cwd.mkdir()
        self.old_cwd = os.getcwd()
        os.chdir(self.cwd)

    def tearDown(self):
        os.chdir(self.old_cwd)
        self.tempdir.cleanup()

    def write(self, relative, content):
        path = self.cwd / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def run_cli(self, args):
        output = io.StringIO()
        with patch("pathlib.Path.home", return_value=self.home), redirect_stdout(output):
            return_code = main(args)
        return return_code, output.getvalue()

    def test_init_creates_project_config_and_profile(self):
        return_code, _ = self.run_cli(["init"])
        self.assertEqual(return_code, 0)
        self.assertTrue((self.cwd / ".contextos" / "config.json").is_file())
        self.assertTrue((self.cwd / ".contextos" / "profiles" / "minimal.json").is_file())

    def test_inventory_json(self):
        self.write(
            ".claude/skills/demo/SKILL.md",
            "---\ndescription: demo\n---\nBody",
        )
        return_code, output = self.run_cli(["inventory", "--json"])
        self.assertEqual(return_code, 0)
        data = json.loads(output)
        self.assertIn("demo", {c["name"] for c in data["capabilities"]})

    def test_measure_profile_json(self):
        self.write("CLAUDE.md", "# Instructions")
        self.write(
            ".claude/skills/demo/SKILL.md",
            "---\ndescription: demo\n---\nBody",
        )
        return_code, output = self.run_cli(["measure", "--profile", "minimal", "--json"])
        self.assertEqual(return_code, 0)
        data = json.loads(output)
        self.assertEqual(data["measured"]["counts"]["skill"], 0)
        self.assertEqual(data["measured"]["counts"]["instruction"], 1)

    def test_session_command(self):
        self.write("CLAUDE.md", "# Instructions")
        with patch("sys.stdin", io.StringIO("{}")):
            return_code, output = self.run_cli(["session"])
        self.assertEqual(return_code, 0)
        self.assertIn("instructions=1", output)
        self.assertIn("CLAUDE.md", output)

    def test_launch_json_writes_manifest(self):
        self.write("CLAUDE.md", "# Instructions")
        run_dir = self.cwd / ".contextos" / "runs" / "test"
        return_code, output = self.run_cli(
            [
                "launch",
                "minimal",
                "--command",
                "tool {manifest}",
                "--run-dir",
                str(run_dir),
                "--json",
            ]
        )
        self.assertEqual(return_code, 0)
        data = json.loads(output)
        self.assertTrue(Path(data["manifest"]).is_file())
        self.assertEqual(data["argv"][0], "tool")


if __name__ == "__main__":
    unittest.main()
