"""Hint bar presenter."""

from __future__ import annotations

from domain.enums import ModalState, OnboardingStep, ScreenMode


def present_hint(state) -> str:
    if state.modal_state == ModalState.API_CONFIG_MODAL:
        return "Shift+Tab/Tab switch modal fields. Enter advances and saves on the last field. Esc closes the modal."
    if state.modal_state == ModalState.PREFERENCES_MODAL:
        return "Shift+Tab/Tab switch fields. Enter advances and saves on the last field. Esc closes the modal."
    if state.modal_state == ModalState.START_RUN_CONFIRM:
        return "Enter confirms the queue run. Esc cancels."
    if state.modal_state in {ModalState.NOTICE, ModalState.EXECUTION_LOCKED}:
        return "Esc closes the message."

    if state.center_view == ScreenMode.ONBOARDING:
        if state.onboarding.step == OnboardingStep.API_CONFIG:
            return "Enter opens API configuration. Tab can move to the left status panel."
        if state.onboarding.step == OnboardingStep.PTA_LOGIN:
            return "Enter runs the selected login action. Choose browser open or confirm login."
        return "Esc returns when onboarding is complete."

    if state.center_view == ScreenMode.SETS:
        return "Enter opens a set. Z selects. Space prepares a queue. P toggles task list. Left Enter opens preferences."
    if state.center_view == ScreenMode.PROBLEMS:
        return "Z selects a problem. Space prepares a queue. R refreshes. Esc goes back. Left Enter opens preferences."
    if state.center_view == ScreenMode.QUEUE:
        return "Space starts or resumes. X pauses. S submits the latest version. Enter opens attempts."
    if state.center_view == ScreenMode.ATTEMPTS:
        return "Esc returns to queue. C/J/D/T switch result, code, diff, and prompt."
    return ""
