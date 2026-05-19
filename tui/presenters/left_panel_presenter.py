"""Left panel presenter."""

from __future__ import annotations

from domain.enums import ScreenMode
from tui.view_models import ListRow, read_items, read_value


def _health_label(state, prefix: str, fallback: str) -> str:
    snapshot = read_value(state, "health_snapshot", default=None) or read_value(
        getattr(state, "ui", None),
        "health_snapshot",
        default=None,
    )
    if snapshot is not None:
        if prefix == "PTA":
            label = read_value(
                read_value(snapshot, "pta", default=None),
                "label",
                "state",
                default=read_value(snapshot, "pta_label", "pta_status", default=None),
            )
        else:
            label = read_value(
                read_value(snapshot, "api", default=None),
                "label",
                "state",
                default=read_value(snapshot, "api_label", "api_status", default=None),
            )
        if label:
            return f"{prefix}: {label}"
    return fallback


def _action_card_rows(state) -> list[ListRow] | None:
    action_card = read_value(state, "left_action_card", default=None) or read_value(
        getattr(state, "ui", None),
        "left_action_card",
        default=None,
    )
    if action_card is None:
        return None
    rows: list[ListRow] = []
    for item in read_items(action_card, "rows", "actions", "items"):
        prompt = str(read_value(item, "prompt", "label", "title", default="")).strip()
        if not prompt:
            continue
        rows.append(
            ListRow(
                prompt,
                payload=item,
                disabled=bool(read_value(item, "disabled", default=False)),
                row_id=str(read_value(item, "row_id", "id", "action_id", default="")),
            )
        )
    return rows


def present_left_rows(state) -> list[ListRow]:
    card_rows = _action_card_rows(state)
    if card_rows is not None:
        return card_rows

    if state.center_view in {ScreenMode.QUEUE, ScreenMode.ATTEMPTS}:
        return [
            ListRow(f"Queue: {state.queue.lifecycle}", row_id="queue-state", disabled=True),
            ListRow(f"Policy: {state.preferences.submission_policy}", row_id="queue-policy", disabled=True),
            ListRow("Open preferences", row_id="preferences"),
        ]
    if state.center_view == ScreenMode.ONBOARDING:
        return [
            ListRow(_health_label(state, "PTA", f"PTA: {state.health.pta_label()}"), row_id="status-pta"),
            ListRow(_health_label(state, "API", f"API: {state.health.api_label()}"), row_id="status-api"),
            ListRow("Open API and queue settings", row_id="onboarding-config"),
        ]
    return [
        ListRow(_health_label(state, "PTA", f"PTA: {state.health.pta_label()}"), row_id="status-pta"),
        ListRow(_health_label(state, "API", f"API: {state.health.api_label()}"), row_id="status-api"),
        ListRow(f"Selected: {state.selection_count()}", row_id="selection-summary", disabled=True),
        ListRow("Open preferences", row_id="preferences"),
    ]
