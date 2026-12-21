import unittest

from contextos.models import Capability, Inventory
from contextos.session import build_session_summary


class SessionTests(unittest.TestCase):
    def test_build_session_summary(self):
        inventory = Inventory(
            capabilities=[
                Capability(kind="skill", name="alpha", scope="user"),
                Capability(kind="mcp_server", name="server", scope="user"),
                Capability(kind="instruction", name="CLAUDE.md", scope="project"),
            ]
        )
        summary = build_session_summary(inventory)
        self.assertIn("skills=1", summary)
        self.assertIn("MCP servers=1", summary)
        self.assertIn("instructions=1", summary)
        self.assertIn("CLAUDE.md", summary)
        self.assertIn("/contextos:context", summary)

    def test_empty_inventory_summary(self):
        summary = build_session_summary(Inventory())
        self.assertIn("skills=0", summary)
        self.assertIn("none discovered", summary)


if __name__ == "__main__":
    unittest.main()
