"""Hint bar presenter."""

from __future__ import annotations

from domain.enums import ScreenMode
from tui.presenters.modal_presenter import present_modal
from tui.ui_text import is_startup_loading_screen, localize_text
from tui.view_models import read_value


def present_hint(state) -> str:
    modal = present_modal(state)
    if modal is not None and modal.hint:
        return modal.hint

    snapshot = read_value(state, "hint_snapshot", default=None) or read_value(getattr(state, "ui", None), "hint_snapshot", default=None)
    if snapshot is not None:
        message = read_value(snapshot, "message", "hint", "body", default="")
        if message:
            return localize_text(message)

    if is_startup_loading_screen(state):
        return "启动中，请稍候。"

    if state.center_view == ScreenMode.HOME:
        return "↑↓ 选择，Enter 进入，Esc 返回。"
    if state.center_view in {ScreenMode.API_CONFIG, ScreenMode.PREFERENCES}:
        return "↑↓ 选择字段，Enter 编辑或保存，Esc 返回。"
    if state.center_view == ScreenMode.PTA_LOGIN:
        return "↑↓ 选择动作，Enter 执行，Esc 返回。"
    if state.center_view == ScreenMode.SETS:
        return "↑↓ 选择题集，Enter 进入，Esc 返回。"
    if state.center_view == ScreenMode.PROBLEMS:
        return "↑↓ 选择题目，Enter 选择或取消，Esc 返回。"
    if state.center_view == ScreenMode.QUEUE:
        return "↑↓ 选择队列项，Enter 查看，Esc 返回。"
    if state.center_view == ScreenMode.ATTEMPTS:
        return "↑↓ 选择记录，Esc 返回。"
    return ""
