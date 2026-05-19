"""PTA authentication workflow use cases."""

from __future__ import annotations

from domain.presentation import AuthActionResult
from infra.pta_service import PtaService, PtaServiceError


AuthResult = AuthActionResult


class AuthUseCase:
    def __init__(self, pta_service: PtaService) -> None:
        self.pta_service = pta_service

    def open_manual_login_browser(self, resume_action: str | None = None) -> AuthActionResult:
        try:
            _, message = self.pta_service.open_manual_login()
        except PtaServiceError as exc:
            browser_state, browser_label = self.pta_service.probe_browser()
            return AuthActionResult(
                success=False,
                state="failed",
                message=str(exc),
                error_kind="browser_launch_failed",
                next_action="open_login",
                browser_state=browser_state,
                browser_label=browser_label,
                resume_action=resume_action,
                interrupts_workflow=True,
                can_resume_client=False,
            )

        browser_state, browser_label = self.pta_service.probe_browser()
        return AuthActionResult(
            success=True,
            state="logging_in",
            message=message,
            error_kind="",
            next_action="confirm_login",
            browser_state=browser_state,
            browser_label=browser_label,
            resume_action=resume_action,
            interrupts_workflow=True,
            can_resume_client=False,
        )

    def confirm_manual_login(self, resume_action: str | None = None) -> AuthActionResult:
        try:
            success, message = self.pta_service.confirm_manual_login()
        except PtaServiceError as exc:
            error_message = str(exc)
            lowered = error_message.lower()
            if "session" in lowered:
                error_kind = "session_unreadable"
            else:
                error_kind = "auth_probe_failed"
            browser_state, browser_label = self.pta_service.probe_browser()
            return AuthActionResult(
                success=False,
                state="failed",
                message=error_message,
                error_kind=error_kind,
                next_action="confirm_login",
                browser_state=browser_state,
                browser_label=browser_label,
                resume_action=resume_action,
                interrupts_workflow=True,
                can_resume_client=False,
            )

        browser_state, browser_label = self.pta_service.probe_browser()
        if success:
            return AuthActionResult(
                success=True,
                state="ready",
                message=message,
                error_kind="",
                next_action="none",
                browser_state=browser_state,
                browser_label=browser_label,
                resume_action=resume_action,
                interrupts_workflow=False,
                can_resume_client=True,
            )

        return AuthActionResult(
            success=False,
            state="logging_in",
            message=message,
            error_kind="login_incomplete",
            next_action="confirm_login",
            browser_state=browser_state,
            browser_label=browser_label,
            resume_action=resume_action,
            interrupts_workflow=True,
            can_resume_client=False,
        )
