"""Status bar presenter."""

from __future__ import annotations

from tui.ui_text import localize_text
from tui.view_models import read_value, select_health_snapshot


def present_status(state) -> str:
    snapshot = select_health_snapshot(state)
    if snapshot is not None:
        pta = str(read_value(read_value(snapshot, "pta", default=None), "label", default=read_value(read_value(snapshot, "pta", default=None), "state", default="-")) or "-")
        api = str(read_value(read_value(snapshot, "api", default=None), "label", default=read_value(read_value(snapshot, "api", default=None), "state", default="-")) or "-")
        model = str(read_value(read_value(snapshot, "api", default=None), "model", default="-") or "-")
        return f"PTA {localize_text(pta)}  |  API {localize_text(api)}  |  妯″瀷 {model}"
    return (
        f"PTA {localize_text(state.health.pta_label())}  |  "
        f"API {localize_text(state.health.api_label())}  |  "
        f"妯″瀷 {state.health.model_name or '-'}"
    )
