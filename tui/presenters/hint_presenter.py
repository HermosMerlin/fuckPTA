"""Hint bar presenter."""

from __future__ import annotations

from domain.enums import ModalState, OnboardingStep, ScreenMode
from tui.presenters.modal_presenter import present_modal
from tui.view_models import read_value


def present_hint(state) -> str:
    modal = present_modal(state)
    if modal is not None and modal.hint:
        return modal.hint

    snapshot = read_value(state, "hint_snapshot", default=None) or read_value(
        getattr(state, "ui", None),
        "hint_snapshot",
        default=None,
    )
    if snapshot is not None:
        message = read_value(snapshot, "message", "hint", "body", default="")
        if message:
            return str(message)

    if state.center_view == ScreenMode.ONBOARDING:
        if state.onboarding.step == OnboardingStep.API_CONFIG:
            return "Enter opens API configuration. Tab can move to the left status panel."
        if state.onboarding.step == OnboardingStep.PTA_LOGIN:
            return "Enter runs the selected login action. Choose browser open or confirm login."
        return "Esc returns when onboarding is complete."

    if state.center_view == ScreenMode.SETS:
        return "Enter opens the highlighted set. Z selects the whole set. Space moves to review after you have a selection."
    if state.center_view == ScreenMode.PROBLEMS:
        return "Z selects the highlighted problem. Space moves to review. R reloads this set. Esc goes back."
    if state.center_view == ScreenMode.REVIEW_SELECTION:
        return "Space prepares the queue. Esc returns. X clears all selections. Review the scope before running."
    if state.center_view == ScreenMode.QUEUE:
        return "Space starts or resumes. X pauses. S submits the latest version. Enter opens attempts."
    if state.center_view == ScreenMode.ATTEMPTS:
        return "Esc returns to queue. C/J/D/T switch result, code, diff, and prompt."
    return ""
