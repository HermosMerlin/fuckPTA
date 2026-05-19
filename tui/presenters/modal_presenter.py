"""Modal presenter."""

from __future__ import annotations

from domain.enums import ModalState
from tui.view_models import ModalViewModel, read_text_block, read_value


def _modal_hint(modal_state: str | None) -> str:
    if modal_state == ModalState.API_CONFIG_MODAL:
        return "Shift+Tab/Tab switch modal fields. Enter advances and saves on the last field. Esc closes the modal."
    if modal_state == ModalState.PREFERENCES_MODAL:
        return "Shift+Tab/Tab switch fields. Enter advances and saves on the last field. Esc closes the modal."
    if modal_state == ModalState.START_RUN_CONFIRM:
        return "Enter confirms the queue run. Esc cancels."
    if modal_state in {ModalState.NOTICE, ModalState.EXECUTION_LOCKED}:
        return "Esc closes the message."
    return ""


def present_modal(state) -> ModalViewModel | None:
    modal_payload = read_value(getattr(state, "ui", None), "modal_payload", default={}) or {}
    ui_error = read_value(state, "ui_error", default=None) or read_value(getattr(state, "errors", None), "ui_error", default=None)
    ui_error_message = read_text_block(ui_error, "body", "message", "detail")
    if state.modal_state == ModalState.API_CONFIG_MODAL:
        body = "Save the API key together with solver profile and queue concurrency. PTA login is the next step."
        if state.ui.notice_content:
            body = f"{body}\n\n{state.ui.notice_content}"
        return ModalViewModel(
            title="API Configuration",
            body=body,
            show_api_key_input=True,
            show_solver_profile_input=True,
            show_queue_concurrency_input=True,
            hint=_modal_hint(state.modal_state),
            input_ids=("api-key-input", "solver-profile-input", "queue-concurrency-input"),
        )
    if state.modal_state == ModalState.PREFERENCES_MODAL:
        body = "Update solver profile and queue concurrency for upcoming queue runs."
        if state.ui.notice_content:
            body = f"{body}\n\n{state.ui.notice_content}"
        return ModalViewModel(
            title="Preferences",
            body=body,
            show_solver_profile_input=True,
            show_queue_concurrency_input=True,
            hint=_modal_hint(state.modal_state),
            input_ids=("solver-profile-input", "queue-concurrency-input"),
        )
    if state.modal_state == ModalState.START_RUN_CONFIRM:
        return ModalViewModel(
            title="Start Queue",
            body=f"Confirm queue preparation and immediate start for {modal_payload.get('selection_count', 0)} selected item(s).",
            hint=_modal_hint(state.modal_state),
        )
    if state.modal_state == ModalState.EXECUTION_LOCKED:
        return ModalViewModel(
            title="Execution Locked",
            body=ui_error_message or state.ui.notice_content or "Queue execution is locked until API and PTA are ready.",
            hint=_modal_hint(state.modal_state),
        )
    if state.modal_state == ModalState.NOTICE:
        return ModalViewModel(
            title=str(modal_payload.get("title", "Notice")),
            body=str(modal_payload.get("body", ui_error_message or state.ui.notice_content)),
            hint=_modal_hint(state.modal_state),
        )
    return None
