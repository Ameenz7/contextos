from __future__ import annotations

from .models import Capability, Inventory

_KINDS = ("skill", "command", "agent", "mcp_server", "plugin", "hook", "instruction", "knowledge")


def measure_inventory(inventory: Inventory, selected: list[Capability] | None = None) -> dict:
    capabilities = inventory.capabilities if selected is None else selected
    counts = {kind: 0 for kind in _KINDS}
    disk_bytes = {kind: 0 for kind in _KINDS}
    for capability in capabilities:
        counts[capability.kind] = counts.get(capability.kind, 0) + 1
        if capability.disk_bytes is not None:
            disk_bytes[capability.kind] = disk_bytes.get(capability.kind, 0) + capability.disk_bytes
    measured = {
        "counts": counts,
        "counts_by_scope": {},
        "disk_bytes": disk_bytes,
        "total_disk_bytes": sum(disk_bytes.values()),
    }
    for capability in capabilities:
        scope_key = f"{capability.kind}:{capability.scope}"
        measured["counts_by_scope"][scope_key] = measured["counts_by_scope"].get(scope_key, 0) + 1
    estimates = {
        "active_skill_metadata_chars": sum(
            capability.metadata_chars or 0
            for capability in capabilities
            if capability.kind == "skill"
        ),
        "active_instruction_chars": sum(
            capability.disk_bytes or 0
            for capability in capabilities
            if capability.kind in {"instruction", "knowledge"}
        ),
        "skill_full_body_chars_if_all_invoked": sum(
            capability.disk_bytes or 0
            for capability in capabilities
            if capability.kind == "skill"
        ),
        "active_mcp_servers": counts.get("mcp_server", 0),
        "active_hooks": counts.get("hook", 0),
    }
    return {
        "measured": measured,
        "estimates": estimates,
        "unmeasurable": inventory.unmeasurable,
    }
