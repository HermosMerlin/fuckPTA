"""Compatibility presenter for the deprecated left panel."""

from __future__ import annotations

from tui.view_models import ListRow


def present_left_rows(state) -> list[ListRow]:
    return [
        ListRow(f"Step: {state.center_view}", row_id="step", disabled=True),
        ListRow(f"Selected: {state.selection_count()}", row_id="selection-count", disabled=True),
        ListRow("Open preferences", row_id="preferences"),
    ]
