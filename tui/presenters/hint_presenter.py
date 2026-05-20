"""Hint bar presenter."""

from __future__ import annotations

from domain.enums import ScreenMode
from tui.presenters.modal_presenter import present_modal
from tui.ui_text import is_startup_loading_screen, localize_text
from tui.view_models import read_value, select_hint_snapshot, select_queue_snapshot


def present_hint(state) -> str:
    modal = present_modal(state)
    if modal is not None and modal.hint:
        return modal.hint

    snapshot = select_hint_snapshot(state)
    if snapshot is not None:
        message = read_value(snapshot, "message", "hint", "body", default="")
        if message:
            return localize_text(message)

    if is_startup_loading_screen(state):
        return "启动中，请稍候。"

    if state.center_view == ScreenMode.HOME:
        return "↑↓ 选择题单，Enter 选中/取消，Space 开始执行，P 设置。"
    if state.center_view == ScreenMode.PREFERENCES:
        return "↑↓ 选择入口，Enter 打开，Esc 返回首页。"
    if state.center_view == ScreenMode.API_CONFIG:
        return "↑↓ 选择字段，Enter 编辑或保存，Esc 返回设置页。"
    if state.center_view == ScreenMode.PTA_LOGIN:
        return "↑↓ 选择动作，Enter 执行，Esc 返回设置页。"
    if state.center_view == ScreenMode.SETS:
        return "兼容页：Esc 返回首页。"
    if state.center_view == ScreenMode.PROBLEMS:
        return "兼容页：Esc 返回首页。"
    if state.center_view == ScreenMode.QUEUE:
        if _queue_submit_available(state):
            return "Space/S 提交当前版本，X 暂停，Esc 返回首页。"
        if _queue_lifecycle(state) == "ready":
            return "Space 开始队列，Esc 返回首页。"
        return "Space 继续队列，X 暂停，Esc 返回首页。"
    if state.center_view == ScreenMode.ATTEMPTS:
        return "旧尝试页兼容模式，Esc 返回执行工作台。"
    return ""


def _queue_submit_available(state) -> bool:
    task = state.queue.current_task
    if task is not None:
        current_item = task.current_item()
        return bool(current_item is not None and current_item.last_attempt_id and current_item.status == "review_ready")

    snapshot = select_queue_snapshot(state)
    current = read_value(snapshot, "current", default=None) if snapshot is not None else None
    status = str(read_value(current, "status", default="") or "")
    next_action = str(read_value(current, "next_action_label", default="") or "")
    return status == "review_ready" or next_action == "submit_current"


def _queue_lifecycle(state) -> str:
    live = str(getattr(getattr(state, "queue", None), "lifecycle", "") or "").strip()
    if live and live != "idle":
        return live
    snapshot = select_queue_snapshot(state)
    if snapshot is not None:
        lifecycle = str(read_value(snapshot, "lifecycle", default="") or "").strip()
        if lifecycle:
            return lifecycle
    return live
