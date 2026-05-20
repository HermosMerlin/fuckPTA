"""Modal presenter."""

from __future__ import annotations

from domain.enums import ModalState
from tui.ui_text import localize_text
from tui.view_models import ModalViewModel, read_text_block, read_value


def _modal_hint(modal_state: str | None) -> str:
    if modal_state == ModalState.API_CONFIG_MODAL:
        return "Shift+Tab/Tab 切换字段。Enter 前进，并在最后一个字段保存。Esc 关闭弹窗。"
    if modal_state == ModalState.PREFERENCES_MODAL:
        return "Shift+Tab/Tab 切换字段。Enter 前进，并在最后一个字段保存。Esc 关闭弹窗。"
    if modal_state == ModalState.START_RUN_CONFIRM:
        return "Enter 确认启动队列。Esc 取消。"
    if modal_state in {ModalState.NOTICE, ModalState.EXECUTION_LOCKED}:
        return "Esc 关闭提示。"
    return ""


def present_modal(state) -> ModalViewModel | None:
    modal_payload = read_value(getattr(state, "ui", None), "modal_payload", default={}) or {}
    ui_error = read_value(state, "ui_error", default=None) or read_value(getattr(state, "errors", None), "ui_error", default=None)
    ui_error_message = read_text_block(ui_error, "body", "message", "detail")
    if state.modal_state == ModalState.API_CONFIG_MODAL:
        body = "请保存 API Key、求解配置和队列并发数。下一步将进入 PTA 登录。"
        if state.ui.notice_content:
            body = f"{body}\n\n{state.ui.notice_content}"
        return ModalViewModel(
            title="API 配置",
            body=body,
            show_api_key_input=True,
            show_solver_profile_input=True,
            show_queue_concurrency_input=True,
            hint=_modal_hint(state.modal_state),
            input_ids=("api-key-input", "solver-profile-input", "queue-concurrency-input"),
        )
    if state.modal_state == ModalState.PREFERENCES_MODAL:
        body = "更新后续队列运行使用的求解配置与并发数。"
        if state.ui.notice_content:
            body = f"{body}\n\n{state.ui.notice_content}"
        return ModalViewModel(
            title="偏好设置",
            body=body,
            show_solver_profile_input=True,
            show_queue_concurrency_input=True,
            hint=_modal_hint(state.modal_state),
            input_ids=("solver-profile-input", "queue-concurrency-input"),
        )
    if state.modal_state == ModalState.START_RUN_CONFIRM:
        return ModalViewModel(
            title="启动队列",
            body=f"确认准备并立即启动队列，共 {modal_payload.get('selection_count', 0)} 项。",
            hint=_modal_hint(state.modal_state),
        )
    if state.modal_state == ModalState.EXECUTION_LOCKED:
        return ModalViewModel(
            title="当前不可执行",
            body=localize_text(ui_error_message or state.ui.notice_content or "API 与 PTA 就绪前，无法执行队列。"),
            hint=_modal_hint(state.modal_state),
        )
    if state.modal_state == ModalState.NOTICE:
        return ModalViewModel(
            title=localize_text(modal_payload.get("title", "提示")),
            body=localize_text(modal_payload.get("body", ui_error_message or state.ui.notice_content)),
            hint=_modal_hint(state.modal_state),
        )
    return None
