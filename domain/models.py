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
    full_set_ids: list[str] = field(default_factory=list)
    subset_problem_ids: dict[str, list[str]] = field(default_factory=dict)

    @property
    def set_ids(self) -> list[str]:
        ordered: list[str] = []
        for set_id in self.full_set_ids:
            if set_id not in ordered:
                ordered.append(set_id)
        for set_id in self.subset_problem_ids:
            if set_id not in ordered:
                ordered.append(set_id)
        return ordered
