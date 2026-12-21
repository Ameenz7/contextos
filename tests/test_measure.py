import unittest

from contextos.measure import measure_inventory
from contextos.models import Capability, Inventory


class MeasureTests(unittest.TestCase):
    def make_inventory(self):
        return Inventory(
            capabilities=[
                Capability(
                    kind="skill",
                    name="alpha",
                    scope="user",
                    disk_bytes=100,
                    metadata_chars=20,
                ),
                Capability(
                    kind="instruction",
                    name="CLAUDE.md",
                    scope="project",
                    disk_bytes=50,
                ),
                Capability(kind="mcp_server", name="server", scope="user"),
                Capability(kind="hook", name="PreToolUse", scope="project"),
            ]
        )

    def test_measure_all_capabilities(self):
        result = measure_inventory(self.make_inventory())
        measured = result["measured"]
        estimates = result["estimates"]
        self.assertEqual(measured["counts"]["skill"], 1)
        self.assertEqual(measured["counts"]["mcp_server"], 1)
        self.assertEqual(measured["total_disk_bytes"], 150)
        self.assertEqual(estimates["active_skill_metadata_chars"], 20)
        self.assertEqual(estimates["active_instruction_chars"], 50)
        self.assertEqual(estimates["skill_full_body_chars_if_all_invoked"], 100)
        self.assertEqual(estimates["active_mcp_servers"], 1)
        self.assertEqual(estimates["active_hooks"], 1)

    def test_measure_selected_capabilities(self):
        inventory = self.make_inventory()
        selected = [
            capability
            for capability in inventory.capabilities
            if capability.kind == "instruction"
        ]
        result = measure_inventory(inventory, selected)
        self.assertEqual(result["measured"]["counts"]["skill"], 0)
        self.assertEqual(result["measured"]["total_disk_bytes"], 50)
        self.assertEqual(result["estimates"]["active_instruction_chars"], 50)


if __name__ == "__main__":
    unittest.main()
