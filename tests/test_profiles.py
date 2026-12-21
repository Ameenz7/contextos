import json
import tempfile
import unittest
from pathlib import Path

from contextos.models import Capability, Inventory
from contextos.profiles import Profile, get_profile, load_profiles, select_capabilities


class ProfileTests(unittest.TestCase):
    def make_inventory(self):
        return Inventory(
            capabilities=[
                Capability(kind="skill", name="alpha", scope="user"),
                Capability(kind="skill", name="beta", scope="project"),
                Capability(kind="instruction", name="CLAUDE.md", scope="project"),
                Capability(kind="mcp_server", name="server", scope="user"),
                Capability(kind="plugin", name="plugin", scope="user"),
            ]
        )

    def test_select_capabilities_with_include_and_exclude(self):
        inventory = self.make_inventory()
        profile = Profile(
            name="test",
            include=["*"],
            exclude=["plugin:*", "mcp_server:*"],
        )
        selected = select_capabilities(inventory, profile)
        self.assertEqual(
            {capability.name for capability in selected},
            {"alpha", "beta", "CLAUDE.md"},
        )

    def test_builtin_profiles_load(self):
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            home = root / "home"
            cwd = root / "repo"
            home.mkdir()
            cwd.mkdir()
            profiles = load_profiles(home=home, cwd=cwd)
        self.assertIn("full", profiles)
        self.assertIn("minimal", profiles)
        self.assertIn("instructions-only", profiles)

    def test_custom_profile_overrides_builtin(self):
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            home = root / "home"
            cwd = root / "repo"
            home.mkdir()
            (cwd / ".contextos" / "profiles").mkdir(parents=True)
            profile_path = cwd / ".contextos" / "profiles" / "minimal.json"
            profile_path.write_text(
                json.dumps({"include": ["skill:alpha"]}),
                encoding="utf-8",
            )
            profiles = load_profiles(home=home, cwd=cwd)
            profile = get_profile("minimal", profiles)
            selected = select_capabilities(self.make_inventory(), profile)
            self.assertEqual([c.name for c in selected], ["alpha"])

    def test_invalid_profile_raises(self):
        with tempfile.TemporaryDirectory() as tempdir:
            root = Path(tempdir)
            home = root / "home"
            cwd = root / "repo"
            home.mkdir()
            cwd.mkdir()
            (cwd / ".contextos" / "profiles").mkdir(parents=True)
            profile_path = cwd / ".contextos" / "profiles" / "broken.json"
            profile_path.write_text(
                json.dumps({"include": "skill:*"}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                load_profiles(home=home, cwd=cwd)


if __name__ == "__main__":
    unittest.main()
