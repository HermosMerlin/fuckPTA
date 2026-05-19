"""Action primitives for the state-driven TUI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class Action:
    type: str
    payload: dict[str, Any] = field(default_factory=dict)


def action(action_type: str, **payload: Any) -> Action:
    return Action(type=action_type, payload=payload)
