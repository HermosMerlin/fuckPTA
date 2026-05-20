"""PTA authentication workflow use cases."""

from __future__ import annotations

from domain.presentation import AuthActionResult
from infra.pta_service import PtaService, PtaServiceError
from pta_models import ManualLoginOutcome


AuthResult = AuthActionResult


class AuthUseCase:
    def __init__(self, pta_service: PtaService) -> None:
        self.pta_service = pta_service

    def open_manual_login_browser(self, resume_action: str | None = None) -> AuthActionResult:
        try:
            outcome = self.pta_service.open_manual_login()
        except PtaServiceError as exc:
            browser_state, browser_label = self.pta_service.probe_browser()
            return self._failure_result(
                outcome=ManualLoginOutcome(
                    success=False,
                    state="failed",
                    message=str(exc),
                    error_kind="browser_launch_failed",
                    browser_state=browser_state,
                    browser_label=browser_label,
                    next_action="open_login",
                    interrupts_workflow=True,
                    can_resume_client=False,
                ),
                resume_action=resume_action,
            )
        return self._to_action_result(outcome, resume_action=resume_action)

    def confirm_manual_login(self, resume_action: str | None = None) -> AuthActionResult:
        try:
            outcome = self.pta_service.confirm_manual_login()
        except PtaServiceError as exc:
            error_message = str(exc)
            lowered = error_message.lower()
            error_kind = "session_unreadable" if "session" in lowered or "会话" in error_message else "session_confirm_failed"
            browser_state, browser_label = self.pta_service.probe_browser()
            return self._failure_result(
                outcome=ManualLoginOutcome(
                    success=False,
                    state="failed",
                    message=error_message,
                    error_kind=error_kind,
                    browser_state=browser_state,
                    browser_label=browser_label,
                    next_action="confirm_login",
                    interrupts_workflow=True,
                    can_resume_client=False,
                ),
                resume_action=resume_action,
            )
        return self._to_action_result(outcome, resume_action=resume_action)

    def _to_action_result(self, outcome: ManualLoginOutcome, *, resume_action: str | None) -> AuthActionResult:
        return AuthActionResult(
            success=outcome.success,
            state=outcome.state,
            message=outcome.message,
            error_kind=outcome.error_kind,
            next_action=outcome.next_action,
            browser_state=outcome.browser_state,
            browser_label=outcome.browser_label,
            resume_action=resume_action or outcome.resume_action or None,
            interrupts_workflow=outcome.interrupts_workflow,
            can_resume_client=outcome.can_resume_client,
        )

    def _failure_result(self, outcome: ManualLoginOutcome, *, resume_action: str | None) -> AuthActionResult:
        return self._to_action_result(outcome, resume_action=resume_action)
