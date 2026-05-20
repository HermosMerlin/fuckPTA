"""Status bar presenter."""

from __future__ import annotations

from tui.ui_text import localize_text
from tui.view_models import read_value


def present_status(state) -> str:
    snapshot = read_value(state, "health_snapshot", default=None) or read_value(
        getattr(state, "ui", None),
        "health_snapshot",
        default=None,
    )
    if snapshot is not None:
        pta = str(
            read_value(
                read_value(snapshot, "pta", default=None),
                "label",
                "state",
                default=read_value(snapshot, "pta_label", "pta_status", default="-"),
            )
        )
        api = str(
            read_value(
                read_value(snapshot, "api", default=None),
                "label",
                "state",
                default=read_value(snapshot, "api_label", "api_status", default="-"),
            )
        )
        model = str(
            read_value(
                read_value(snapshot, "api", default=None),
                "model",
                default=read_value(snapshot, "model_name", "model", default="-"),
            )
        )
        return f"PTA {localize_text(pta)}  |  API {localize_text(api)}  |  模型 {model}"
    return (
        f"PTA {localize_text(state.health.pta_label())}  |  "
        f"API {localize_text(state.health.api_label())}  |  "
        f"模型 {state.health.model_name or '-'}"
    )
