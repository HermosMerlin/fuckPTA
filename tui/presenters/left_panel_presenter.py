"""Left panel presenter."""

from __future__ import annotations

from domain.enums import ScreenMode
from tui.view_models import ListRow


def present_left_rows(state) -> list[ListRow]:
    if state.center_view in {ScreenMode.QUEUE, ScreenMode.ATTEMPTS}:
        return [
            ListRow(f"Queue: {state.queue.lifecycle}", row_id="queue-state", disabled=True),
            ListRow(f"Policy: {state.preferences.submission_policy}", row_id="queue-policy", disabled=True),
            ListRow("Open preferences", row_id="preferences"),
        ]
    if state.center_view == ScreenMode.ONBOARDING:
        return [
            ListRow(f"PTA: {state.health.pta_label()}", row_id="status-pta"),
            ListRow(f"API: {state.health.api_label()}", row_id="status-api"),
            ListRow("Open API and queue settings", row_id="onboarding-config"),
        ]
    return [
        ListRow(f"PTA: {state.health.pta_label()}", row_id="status-pta"),
        ListRow(f"API: {state.health.api_label()}", row_id="status-api"),
        ListRow(f"Selected: {state.selection_count()}", row_id="selection-summary", disabled=True),
        ListRow("Open preferences", row_id="preferences"),
    ]
