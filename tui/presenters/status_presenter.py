"""Status bar presenter."""

from __future__ import annotations


def present_status(state) -> str:
    return (
        f"PTA {state.health.pta_label()}  |  "
        f"API {state.health.api_label()}  |  "
        f"Model {state.health.model_name or '-'}"
    )
