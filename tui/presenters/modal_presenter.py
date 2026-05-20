"""Bottom panel presenter for settings forms and notices."""

from __future__ import annotations

from domain.enums import ModalState, ScreenMode
from tui.ui_text import localize_text
from tui.view_models import ModalViewModel, read_text_block, read_value, select_ui_error


def present_modal(state) -> ModalViewModel | None:
    modal_payload = read_value(getattr(state, "ui", None), "modal_payload", default={}) or {}
    ui_error = select_ui_error(state)
    ui_error_title = str(read_value(ui_error, "title", default="") or "")
    ui_error_message = read_text_block(ui_error, "detail", "message", "body")

    if state.modal_state in {
        ModalState.NOTICE,
        ModalState.EXECUTION_LOCKED,
        ModalState.START_RUN_CONFIRM,
        ModalState.TERMINATE_CONFIRM,
        ModalState.API_CONFIG_MODAL,
        ModalState.PTA_LOGIN_CONFIRM_MODAL,
    }:
        title = localize_text(read_value(modal_payload, "title", default=ui_error_title or "提示"))
        body = localize_text(read_value(modal_payload, "body", default=ui_error_message or state.ui.notice_content))
        if state.modal_state == ModalState.EXECUTION_LOCKED and not body:
            body = localize_text(ui_error_message or state.ui.notice_content or "当前条件未满足，无法开始执行。")
        if state.modal_state in {ModalState.API_CONFIG_MODAL, ModalState.PTA_LOGIN_CONFIRM_MODAL, ModalState.START_RUN_CONFIRM, ModalState.TERMINATE_CONFIRM} or read_value(modal_payload, "confirm_action", default=""):
            return ModalViewModel(title=title, body=body, hint="Enter 确认，Esc 取消。")
        return ModalViewModel(title=title, body=body, hint="Enter 关闭提示，Esc 取消。")

    if state.center_view == ScreenMode.API_CONFIG:
        body = "\n".join(
            [
                "编辑 API Key、求解配置和队列并发。",
                "Enter 在字段与保存动作之间切换。",
            ]
        )
        if state.ui.notice_content:
            body = f"{body}\n\n{state.ui.notice_content}"
        return ModalViewModel(
            title="API 配置",
            body=body,
            show_api_key_input=True,
            show_solver_profile_input=True,
            show_queue_concurrency_input=True,
            hint="Enter 编辑字段，保存后返回。",
            input_ids=("api-key-input", "solver-profile-input", "queue-concurrency-input"),
        )

    if state.center_view == ScreenMode.PREFERENCES:
        body = "\n".join(
            [
                "编辑后续队列运行会使用的偏好项。",
                "Enter 在字段与保存动作之间切换。",
            ]
        )
        if state.ui.notice_content:
            body = f"{body}\n\n{state.ui.notice_content}"
        return ModalViewModel(
            title="偏好设置",
            body=body,
            show_solver_profile_input=True,
            show_queue_concurrency_input=True,
            hint="Enter 编辑字段，保存后返回。",
            input_ids=("solver-profile-input", "queue-concurrency-input"),
        )

    return None
