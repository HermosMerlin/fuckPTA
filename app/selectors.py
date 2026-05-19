"""Pure selectors for the TUI application state."""

from __future__ import annotations

from domain.models import SelectionSnapshot


def selection_snapshot(state) -> SelectionSnapshot:
    full_set_ids, subset_problem_ids = state.selection_snapshot()
    return SelectionSnapshot(
        full_set_ids=full_set_ids,
        subset_problem_ids=subset_problem_ids,
    )
