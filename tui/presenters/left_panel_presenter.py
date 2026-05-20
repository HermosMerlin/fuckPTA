"""Compatibility presenter for the deprecated left panel."""

from __future__ import annotations

from tui.view_models import ListRow


def present_left_rows(state) -> list[ListRow]:
    return [
        ListRow(f"当前页面：{state.center_view}", row_id="step", disabled=True),
        ListRow(f"已选数量：{state.selection_count()}", row_id="selection-count", disabled=True),
        ListRow("打开偏好设置", row_id="preferences"),
    ]
