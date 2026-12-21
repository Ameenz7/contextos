import json
import tempfile
import unittest
from pathlib import Path

from contextos.launch import build_launch_plan, materialize_launch_plan
from contextos.models import Capability, Inventory
from contextos.profiles import Profile


class LaunchTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.inventory = Inventory(
            capabilities=[
                Capability(kind="skill", name="alpha", scope="user", disk_bytes=100),
                Capability(
                    kind="instruction",
                    name="CLAUDE.md",
                    scope="project",
                    disk_bytes=50,
                ),
            ]
        )

    def tearDown(self):
        self.tempdir.cleanup()

    def test_materialize_launch_plan(self):
        profile = Profile(name="minimal", include=["instruction:*"])
        plan = build_launch_plan(
            profile,
            self.inventory,
            "tool --profile {profile} --manifest {manifest}",
        )
        run_dir = Path(self.tempdir.name) / "run"
        manifest, argv, env = materialize_launch_plan(plan, run_dir)

        self.assertTrue(manifest.is_file())
        data = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(
            [c["name"] for c in data["selected_capabilities"]],
            ["CLAUDE.md"],
        )
        self.assertEqual(argv[0], "tool")
        self.assertIn("--profile", argv)
        self.assertIn(str(manifest), argv)
        self.assertEqual(env["CONTEXTOS_PROFILE"], "minimal")
        self.assertEqual(env["CONTEXTOS_MANIFEST"], str(manifest))
        self.assertEqual(env["CONTEXTOS_RUN_DIR"], str(run_dir))

    def test_unknown_placeholder_raises(self):
        profile = Profile(name="minimal", include=["*"])
        plan = build_launch_plan(profile, self.inventory, "tool {unknown}")
        with self.assertRaises(ValueError):
            materialize_launch_plan(plan, Path(self.tempdir.name) / "run")

    def test_empty_command_raises(self):
        profile = Profile(name="minimal", include=["*"])
        plan = build_launch_plan(profile, self.inventory, "   ")
        with self.assertRaises(ValueError):
            materialize_launch_plan(plan, Path(self.tempdir.name) / "run")


if __name__ == "__main__":
    unittest.main()
