"""Status bar presenter."""

from __future__ import annotations

from tui.ui_text import animated_status_label, localize_text
from tui.view_models import read_value, select_health_snapshot


def present_status(state) -> str:
    snapshot = select_health_snapshot(state)
    if snapshot is not None:
        pta_branch = read_value(snapshot, "pta", default=None)
        api_branch = read_value(snapshot, "api", default=None)
        pta_state = str(read_value(pta_branch, "state", default="") or "")
        api_state = str(read_value(api_branch, "state", default="") or "")
        pta = str(read_value(pta_branch, "label", default=pta_state or "-") or "-")
        api = str(read_value(api_branch, "label", default=api_state or "-") or "-")
        model = str(read_value(api_branch, "model", default="-") or "-")
        return f"PTA {_animated_status_text(state, pta, pta_state)}  |  API {_animated_status_text(state, api, api_state)}  |  模型 {model}"
    return (
        f"PTA {_animated_status_text(state, state.health.pta_label(), state.health.pta_session_state)}  |  "
        f"API {_animated_status_text(state, state.health.api_label(), state.health.api_state)}  |  "
        f"模型 {state.health.model_name or '-'}"
    )


def _animated_status_text(state, label: object, status: object) -> str:
    return animated_status_label(state, localize_text(label), status)
