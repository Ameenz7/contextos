import json
import os
import unittest
from unittest.mock import patch

from contextos.favorites import expand_favorites, load_favorites, save_favorites
from contextos.profiles import load_profiles

try:
    from tests.test_apply import ApplyTestCase
except ImportError:
    from test_apply import ApplyTestCase


class FavoritesTests(ApplyTestCase):
    """Runs against the fake Claude CLI from test_apply."""

    def setUp(self):
        super().setUp()
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("XDG_CONFIG_HOME", None)

    def favorites(self):
        return load_favorites(self.home)

    def test_add_remove_set_and_list(self):
        self.assertIn("No favorites yet", self.run_cli(["favorites"])[1])
        self.run_cli(["favorites", "add", "plugin:superpowers", "skill:docs", "skill:docs"])
        self.assertEqual(self.favorites(), ["plugin:superpowers", "skill:docs"])
        self.run_cli(["favorites", "remove", "skill:docs"])
        self.assertEqual(self.favorites(), ["plugin:superpowers"])
        self.run_cli(["favorites", "set", "bundled:dataviz"])
        self.assertEqual(self.favorites(), ["bundled:dataviz"])

    def test_invalid_input_changes_nothing(self):
        self.run_cli(["favorites", "add", "skill:docs"])
        for args in (["add", "superpowers"], ["add", "*"], ["add", "@favorites"], ["add"], ["remove", "skill:nope"]):
            self.assertEqual(self.run_cli(["favorites", *args])[0], 2, args)
        self.assertEqual(self.favorites(), ["skill:docs"])

    def test_available_shows_tokens_and_items_turned_off(self):
        self.run_cli(["favorites", "add", "skill:docs"])
        items = json.loads(self.run_cli(["favorites", "available", "--json"])[1])
        by_selector = {item["selector"]: item for item in items}
        self.assertTrue(by_selector["skill:docs"]["favorite"])
        self.assertEqual(by_selector["skill:docs"]["tokens"], 340)
        self.assertEqual(by_selector["plugin:superpowers"]["tokens"], 80)
        self.run_cli(["apply", "minimal", "--no-measure"])
        # A lean session no longer reports these, so they must come from the saved state.
        with patch("contextos.apply.live_capabilities", return_value=[]):
            again = json.loads(self.run_cli(["favorites", "available", "--json"])[1])
        self.assertEqual({item["selector"] for item in again}, set(by_selector))

    def test_pick_keeps_wildcards_and_rejects_bad_numbers(self):
        self.run_cli(["favorites", "add", "skill:git-*", "skill:docs"])
        with patch("builtins.input", return_value="1, 2"):
            self.assertEqual(self.run_cli(["favorites", "pick"])[0], 0)
        self.assertEqual(self.favorites(), ["skill:git-*", "plugin:ponytail", "plugin:superpowers"])
        for answer in ("0", "999", "x"):
            with patch("builtins.input", return_value=answer):
                self.assertEqual(self.run_cli(["favorites", "pick"])[0], 2)
        with patch("builtins.input", return_value=""):
            self.run_cli(["favorites", "pick"])
        self.assertEqual(len(self.favorites()), 3)

    def test_apply_favorites_keeps_only_favorites(self):
        self.run_cli(["favorites", "add", "plugin:superpowers", "skill:docs", "connector:*"])
        self.assertEqual(self.run_cli(["apply", "favorites", "--no-measure"])[0], 0)
        settings = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(settings["enabledPlugins"], {"ponytail@ponytail": False})
        self.assertEqual(settings["skillOverrides"], {"my-skill": "off", "dataviz": "off"})
        self.assertNotIn("disableClaudeAiConnectors", settings)

    def test_custom_profile_expands_favorites(self):
        save_favorites(["skill:docs"], self.home)
        path = self.cwd / ".contextos" / "profiles" / "work.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"name": "work", "include": ["@favorites", "mcp_server:github"]}), encoding="utf-8")
        profiles = load_profiles(self.home, self.cwd)
        self.assertEqual(profiles["work"].include, ["skill:docs", "mcp_server:github"])
        self.assertEqual(profiles["favorites"].include, ["instruction:*", "knowledge:*", "skill:docs"])
        self.assertEqual(expand_favorites(["@favorites"], []), [])


if __name__ == "__main__":
    unittest.main()
