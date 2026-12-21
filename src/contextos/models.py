from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Capability:
    kind: str
    name: str
    scope: str
    path: str | None = None
    source: str = ""
    disk_bytes: int | None = None
    metadata_chars: int | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Inventory:
    capabilities: list[Capability] = field(default_factory=list)
    unmeasurable: list[dict[str, str]] = field(default_factory=list)
    root: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "capabilities": [capability.to_dict() for capability in self.capabilities],
            "unmeasurable": self.unmeasurable,
        }

    def by_kind(self, kind: str) -> list[Capability]:
        return [capability for capability in self.capabilities if capability.kind == kind]
