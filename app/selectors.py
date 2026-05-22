"""Pure selectors for the TUI application state."""

from __future__ import annotations

from domain.models import SelectionSnapshot


def selection_snapshot(state) -> SelectionSnapshot:
    return SelectionSnapshot(set_ids=state.selection_snapshot())
