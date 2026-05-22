"""Pure domain models shared by the layered TUI architecture."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class HealthBadgeState:
    availability: str
    label: str
    detail: str = ""
    animated: bool = False


@dataclass(slots=True)
class SelectionSnapshot:
    set_ids: list[str] = field(default_factory=list)

    @property
    def full_set_ids(self) -> list[str]:
        ordered: list[str] = []
        for set_id in self.set_ids:
            if set_id not in ordered:
                ordered.append(set_id)
        return ordered
